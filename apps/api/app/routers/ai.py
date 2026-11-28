"""AI page: ask questions about the ticket data in plain language. Project managers (and admins) only."""
import logging
import time
from collections import defaultdict, deque
from datetime import timedelta
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from .. import db
from ..ai import service, store
from ..ai.providers import ProviderError, get_provider
from ..audit import audit
from ..config import settings
from ..deps import require_page

router = APIRouter()
log = logging.getLogger("ai")

RATE_WINDOW_SECONDS = 300
RATE_MAX_REQUESTS = 20
MAX_QUESTION_CHARS = 1000
_recent = defaultdict(deque)  # user id -> times of recent questions (this process only)


class HistoryItem(BaseModel):
    role: Literal["user", "assistant"]
    text: str = Field(max_length=4000)


class AskBody(BaseModel):
    question: str = Field(min_length=1, max_length=MAX_QUESTION_CHARS)
    history: list[HistoryItem] = Field(default_factory=list, max_length=10)


def _clean_history(items):
    """Keep it to alternating user/assistant turns that start with a user message."""
    out = []
    for item in items:
        if not out and item.role != "user":
            continue
        if out and out[-1]["role"] == item.role:
            continue
        out.append({"role": item.role, "text": item.text})
    if out and out[-1]["role"] == "user":
        out.pop()  # the new question follows an assistant answer
    return out


def _data_problem():
    """None when the AI's demonstration data is usable, otherwise a message that says what to do."""
    if db.ai_data_ready():
        return None
    if settings.ai_demo_schema:
        return ("The demonstration tickets are not loaded yet. They are created when the app starts "
                f"(schema '{settings.ai_demo_schema}'); restart the service and check its logs.")
    return ("The sample-data database is not running or is empty. Start it with: "
            "docker compose --profile demo up -d db_demo, then load it with: "
            "docker compose run --rm --build ingest_demo")


def _questions_recently(user_id, now=None):
    """This person's question times inside the short window, oldest first (old ones are dropped)."""
    now = time.time() if now is None else now
    recent = _recent[user_id]
    while recent and now - recent[0] > RATE_WINDOW_SECONDS:
        recent.popleft()
    return recent


def usage(user_id):
    """The two limits this app puts on each person's questions, and how much of each is used right now.

    Both are this app's own rules, counted from its own records. Neither is the AI provider's account balance,
    which the app cannot see.
      daily   AI_DAILY_TOKEN_LIMIT tokens (question + lookups + answer) per person in any 24 hours. Every
              question's size is in the audit log; a question stops counting 24 hours after it was asked.
      burst   RATE_MAX_REQUESTS questions in RATE_WINDOW_SECONDS, counted in this server's memory.
    """
    limit = settings.ai_daily_token_limit
    rows = db.query_all(
        "SELECT at, coalesce((detail->>'total_tokens')::int, 0) AS tokens FROM app_audit_log "
        "WHERE user_id = %s AND action = 'ai_question' AND at > now() - interval '24 hours' ORDER BY at",
        (user_id,),
    )
    used = sum(r["tokens"] for r in rows)
    available_at = None
    if used >= limit:
        left = used
        for r in rows:  # the allowance is free again once enough of the oldest questions are 24 hours old
            left -= r["tokens"]
            if left < limit:
                available_at = r["at"] + timedelta(hours=24)
                break
    recent = _questions_recently(user_id)
    return {
        "daily": {
            "percent_used": min(100, used * 100 // limit) if limit > 0 else 100,
            "reached": used >= limit,
            "window_hours": 24,
            "available_at": available_at,
        },
        "burst": {
            "max_questions": RATE_MAX_REQUESTS,
            "window_minutes": RATE_WINDOW_SECONDS // 60,
            "questions_left": max(0, RATE_MAX_REQUESTS - len(recent)),
        },
    }


@router.get("/status")
def status(user=Depends(require_page("ai"))):
    provider = get_provider()
    problem = _data_problem() if provider else None
    if provider and problem is None:
        service.warm_up()  # opening the page is a good moment to get ready for the first question
    return {
        "enabled": provider is not None and problem is None,
        "provider": provider.name if provider else settings.ai_provider,
        "model": provider.model if provider else settings.ai_model,
        "ticket_text_shared": settings.ai_send_ticket_text,
        "data_source": settings.ai_data_source,
        "link_tickets": False,  # demonstration ticket numbers do not exist in the real data, so never link them
        "history_days": settings.ai_history_days,
        "max_prompts": store.MAX_PROMPTS,
        "max_question_chars": MAX_QUESTION_CHARS,
        "usage": usage(user["id"]) if provider and problem is None else None,
        "reason": problem if provider else (
            "The AI assistant is switched off." if not settings.ai_enabled
            else "The AI assistant needs an API key. Add ANTHROPIC_API_KEY to the .env file and restart the API."
        ),
    }


@router.post("/ask")
def ask(body: AskBody, user=Depends(require_page("ai"))):
    provider = get_provider()
    if provider is None:
        raise HTTPException(status_code=503, detail=status(user)["reason"])
    problem = _data_problem()
    if problem:
        raise HTTPException(status_code=503, detail=problem)

    now = time.time()
    recent = _questions_recently(user["id"], now)
    if len(recent) >= RATE_MAX_REQUESTS:
        raise HTTPException(status_code=429, detail="Too many questions in a short time. Wait a few minutes.")
    if usage(user["id"])["daily"]["reached"]:
        raise HTTPException(status_code=429, detail="The daily AI usage limit has been reached. Try again tomorrow.")
    recent.append(now)

    question = body.question.strip()
    try:
        result = service.ask(user, question, _clean_history(body.history), provider)
    except ProviderError as exc:
        audit(user["id"], "ai_error", {"question": question[:500], "error": exc.user_message})
        raise HTTPException(status_code=exc.status_code, detail=exc.user_message)
    except Exception:  # noqa: BLE001
        log.exception("AI request failed")
        audit(user["id"], "ai_error", {"question": question[:500], "error": "unexpected"})
        raise HTTPException(status_code=500, detail="Something went wrong answering that. Try again.")

    total = result["input_tokens"] + result["output_tokens"]
    audit(user["id"], "ai_question", {
        "question": question,
        "answer": result["answer"][:4000],
        "tools": [{"tool": s["tool"], "arguments": s["arguments"], "summary": s["summary"]} for s in result["steps"]],
        "provider": provider.name,
        "model": provider.model,
        "ticket_text_shared": settings.ai_send_ticket_text,
        "data_source": settings.ai_data_source,
        "input_tokens": result["input_tokens"],
        "output_tokens": result["output_tokens"],
        "total_tokens": total,
        "model_seconds": result.get("model_seconds"),
        "tool_seconds": result.get("tool_seconds"),
    })
    log.info("AI answer for user %s: model %.1fs, lookups %.1fs, %d lookups", user["id"],
             result.get("model_seconds") or 0, result.get("tool_seconds") or 0, len(result["steps"]))
    try:
        store.add_exchange(user["id"], question, result["answer"], result["steps"])
    except Exception:  # noqa: BLE001 - failing to save the chat must not lose the answer
        log.exception("could not save chat history")
    return {
        "answer": result["answer"],
        "steps": result["steps"],
        "model": provider.model,
        "tokens": total,
        "usage": usage(user["id"]),  # so the page can show the new figure without asking again
    }


# ---------------------------------------------------------------- chat history (this user's own)
@router.get("/history")
def get_history(user=Depends(require_page("ai"))):
    return {"days": settings.ai_history_days, "messages": store.load_history(user["id"])}


@router.delete("/history")
def delete_history(user=Depends(require_page("ai"))):
    deleted = store.clear_history(user["id"])
    audit(user["id"], "ai_history_cleared", {"messages": deleted})
    return {"deleted": deleted}


# ---------------------------------------------------------------- saved prompts (this user's own)
class PromptBody(BaseModel):
    text: str = Field(min_length=1, max_length=store.PROMPT_LIMIT_CHARS)


@router.get("/prompts")
def get_prompts(user=Depends(require_page("ai"))):
    return {"prompts": store.list_prompts(user["id"])}


@router.post("/prompts")
def save_prompt(body: PromptBody, user=Depends(require_page("ai"))):
    text = body.text.strip()
    if not text:
        raise HTTPException(status_code=422, detail="The prompt is empty.")
    saved = store.add_prompt(user["id"], text)
    if saved is None:
        raise HTTPException(status_code=409, detail=f"You can keep up to {store.MAX_PROMPTS} saved prompts. Delete one first.")
    return saved


@router.delete("/prompts/{prompt_id}")
def remove_prompt(prompt_id: int, user=Depends(require_page("ai"))):
    if not store.delete_prompt(user["id"], prompt_id):
        raise HTTPException(status_code=404, detail="That prompt was not found.")
    return {"deleted": 1}
