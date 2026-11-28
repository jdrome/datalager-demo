"""Create, list and revoke your own MCP access tokens (Settings page). Signed-in browser session only:
an access token cannot be used here, so a leaked token can never mint more tokens."""
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from .. import mcp_tokens
from ..audit import audit
from ..config import settings
from ..deps import require_page

router = APIRouter()


class NewToken(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    days: int | None = Field(default=None, ge=1)


def _public(row):
    return {k: row[k] for k in ("id", "name", "hint", "created_at", "expires_at", "last_used_at", "revoked_at") if k in row}


@router.get("")
def list_tokens(user=Depends(require_page("ai"))):
    rows = mcp_tokens.list_for(user["id"])
    return {
        "enabled": settings.mcp_enabled,
        "max_active": mcp_tokens.MAX_ACTIVE,
        "default_days": settings.mcp_token_default_days,
        "max_days": settings.mcp_token_max_days,
        "tokens": [{**_public(r), "active": r["active"]} for r in rows],
    }


@router.post("")
def create_token(body: NewToken, request: Request, user=Depends(require_page("ai"))):
    if not settings.mcp_enabled:
        raise HTTPException(status_code=503, detail="The MCP server is switched off.")
    name = body.name.strip()
    if not name:
        raise HTTPException(status_code=422, detail="Give the token a name.")
    days = min(body.days or settings.mcp_token_default_days, settings.mcp_token_max_days)
    secret, row = mcp_tokens.create(user["id"], name, days)
    if secret is None:
        raise HTTPException(status_code=409, detail=f"You can have {mcp_tokens.MAX_ACTIVE} active tokens. Revoke one first.")
    audit(user["id"], "mcp_token_created", {"token_id": row["id"], "name": name, "days": days})
    return {**_public(row), "active": True, "token": secret}


@router.delete("/{token_id}")
def revoke_token(token_id: int, user=Depends(require_page("ai"))):
    if not mcp_tokens.revoke(user["id"], token_id):
        raise HTTPException(status_code=404, detail="That token was not found.")
    audit(user["id"], "mcp_token_revoked", {"token_id": token_id})
    return {"revoked": 1}
