"""The AI page shows how much of a person's allowance is used. Every figure must come from this app's own records."""
from datetime import datetime, timedelta, timezone

import pytest

from app.ai import providers
from app.ai.providers import ModelTurn, Provider
from app.config import settings
from app.routers import ai as ai_router
from tests.conftest import connect


class Scripted(Provider):
    """Answers at once and reports a fixed size, like a real model reports its token counts."""
    name, model = "scripted", "scripted-1"

    def __init__(self, input_tokens, output_tokens):
        self.sizes = (input_tokens, output_tokens)

    def complete(self, system, messages, tools):
        return ModelTurn(text="Here is the answer.", input_tokens=self.sizes[0], output_tokens=self.sizes[1])


@pytest.fixture(autouse=True)
def scripted_model(monkeypatch):
    monkeypatch.setattr(settings, "ai_daily_token_limit", 200_000)
    ai_router._recent.clear()
    providers.set_provider_for_tests(Scripted(30_000, 20_000))  # 50,000 of 200,000 = 25% per question
    yield
    providers.set_provider_for_tests(None)
    ai_router._recent.clear()


def usage(client):
    return client.get("/api/ai/status").json()["usage"]


def past_question(username, tokens, hours_ago):
    with connect() as conn:
        conn.execute(
            "INSERT INTO app_audit_log (at, user_id, action, detail) SELECT now() - make_interval(hours => %s), id, "
            "'ai_question', jsonb_build_object('total_tokens', %s::int) FROM app_user WHERE username = %s",
            (hours_ago, tokens, username),
        )


def test_nothing_used_at_the_start(as_user):
    u = usage(as_user("amaya"))
    assert u["daily"] == {"percent_used": 0, "reached": False, "window_hours": 24, "available_at": None}
    assert u["burst"] == {"max_questions": 20, "window_minutes": 5, "questions_left": 20}


def test_a_question_uses_its_real_share_and_the_answer_carries_the_new_figure(as_user):
    amaya = as_user("amaya")
    answer = amaya.post("/api/ai/ask", json={"question": "How many incidents are open?"})
    assert answer.status_code == 200
    assert answer.json()["usage"]["daily"]["percent_used"] == 25
    assert answer.json()["usage"]["burst"]["questions_left"] == 19
    assert usage(amaya) == answer.json()["usage"]


def test_usage_is_each_persons_own(as_user):
    as_user("amaya").post("/api/ai/ask", json={"question": "How many incidents are open?"})
    assert usage(as_user("admin"))["daily"]["percent_used"] == 0
    assert usage(as_user("admin"))["burst"]["questions_left"] == 20


def test_a_question_stops_counting_after_24_hours(as_user):
    past_question("amaya", 100_000, hours_ago=25)
    past_question("amaya", 20_000, hours_ago=23)
    assert usage(as_user("amaya"))["daily"]["percent_used"] == 10


def test_at_the_limit_asking_is_refused_and_the_page_knows_when_it_frees_up(as_user):
    past_question("amaya", 150_000, hours_ago=20)
    past_question("amaya", 60_000, hours_ago=3)
    amaya = as_user("amaya")
    daily = usage(amaya)["daily"]
    assert daily["reached"] is True and daily["percent_used"] == 100
    # dropping the 20-hour-old question (150,000) brings the total under the limit: free again in about 4 hours
    free_at = datetime.fromisoformat(daily["available_at"])
    assert abs(free_at - (datetime.now(timezone.utc) + timedelta(hours=4))) < timedelta(minutes=2)
    refused = amaya.post("/api/ai/ask", json={"question": "How many incidents are open?"})
    assert refused.status_code == 429 and "daily" in refused.json()["detail"].lower()


def test_the_short_window_limit_is_still_enforced(as_user):
    providers.set_provider_for_tests(Scripted(10, 10))
    amaya = as_user("amaya")
    for _ in range(20):
        assert amaya.post("/api/ai/ask", json={"question": "Hello?"}).status_code == 200
    assert usage(amaya)["burst"]["questions_left"] == 0
    assert amaya.post("/api/ai/ask", json={"question": "Hello?"}).status_code == 429


def test_the_page_is_told_nothing_it_could_mistake_for_a_prompt_count_or_a_balance(as_user):
    """No invented "prompts remaining", no raw token numbers and nothing about the provider's account."""
    u = usage(as_user("amaya"))
    assert set(u) == {"daily", "burst"}
    assert set(u["daily"]) == {"percent_used", "reached", "window_hours", "available_at"}


def test_people_without_the_ai_page_get_no_usage(as_user):
    assert as_user("carlos").get("/api/ai/status").status_code == 403
