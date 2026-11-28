"""Sign in with Microsoft, and the administrators' list of who may. See docs/SSO.md."""
import secrets
import time

import jwt
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field

from .. import microsoft, sso_users
from ..audit import audit
from ..config import settings
from ..deps import require_admin
from ..ratelimit import FailureLimiter
from ..roles import ROLES
from ..security import create_token

router = APIRouter()
admin_router = APIRouter()

STATE_COOKIE = "ms_signin"
CALLBACK_PATH = "/api/auth/microsoft/callback"
_failures = FailureLimiter(20, 15 * 60)  # per address, across failed Microsoft sign-ins


def clear_limits():
    _failures.clear()


def _address(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def _redirect_uri(request: Request) -> str:
    return settings.microsoft_redirect_uri or f"{str(request.base_url).rstrip('/')}{CALLBACK_PATH}"


def _back_to_login(error: str | None = None):
    response = RedirectResponse(f"/login?sso_error={error}" if error else "/login", status_code=303)
    response.delete_cookie(STATE_COOKIE, path="/api/auth/microsoft")
    return response


@router.get("/providers")
def providers():
    """Tells the sign-in page which buttons to show. Public."""
    return {"microsoft": microsoft.enabled()}


@router.get("/microsoft/login")
def start(request: Request):
    if not microsoft.enabled():
        return _back_to_login("disabled")
    state, nonce = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
    verifier, challenge = microsoft.new_pkce()
    # The secrets we need on return travel in a short-lived signed cookie, readable only by this site.
    cookie = jwt.encode(
        {"s": state, "n": nonce, "v": verifier, "exp": int(time.time()) + 600}, settings.jwt_secret, algorithm="HS256"
    )
    response = RedirectResponse(microsoft.authorize_url(_redirect_uri(request), state, nonce, challenge), status_code=303)
    response.set_cookie(
        STATE_COOKIE, cookie, max_age=600, httponly=True, samesite="lax", secure=settings.cookie_secure,
        path="/api/auth/microsoft",
    )
    return response


@router.get("/microsoft/callback")
def finish(request: Request, code: str | None = None, state: str | None = None, error: str | None = None):
    address = _address(request)
    if not microsoft.enabled():
        return _back_to_login("disabled")
    if _failures.blocked(address):
        audit(None, "sso_blocked", {})
        return _back_to_login("blocked")
    if error:  # the person pressed Cancel at Microsoft, or Microsoft refused
        return _back_to_login("cancelled")

    try:
        saved = jwt.decode(request.cookies.get(STATE_COOKIE, ""), settings.jwt_secret, algorithms=["HS256"])
        if not code or not state or not secrets.compare_digest(str(saved["s"]), state):
            raise microsoft.SignInError("failed", "state mismatch")
        claims = microsoft.verify_id_token(
            microsoft.exchange_code(code, _redirect_uri(request), saved["v"]), saved["n"]
        )
        email = sso_users.clean_email(claims.get("email") or claims.get("preferred_username") or "")
        oid = claims.get("oid")
        if not email or not oid:
            raise microsoft.SignInError("failed", "token has no email or object id")
    except jwt.PyJWTError:
        _failures.record(address)
        audit(None, "sso_failed", {"why": "sign-in session expired or missing"})
        return _back_to_login("expired")
    except (microsoft.SignInError, KeyError) as exc:
        _failures.record(address)
        audit(None, "sso_failed", {"why": str(exc)[:120]})
        return _back_to_login(getattr(exc, "code", "failed"))

    user, reason = sso_users.sign_in(email, oid, str(claims.get("name") or ""))
    if user is None:
        _failures.record(address)
        # The email was verified by Microsoft, so it is safe to record: it tells an admin who to approve.
        audit(None, "sso_denied", {"reason": reason, "email": email})
        return _back_to_login(reason)

    response = _back_to_login()
    response.set_cookie(
        key=settings.cookie_name, value=create_token(user["id"], settings.jwt_secret, settings.token_hours),
        max_age=settings.token_hours * 3600, httponly=True, samesite="lax", secure=settings.cookie_secure, path="/",
    )
    audit(user["id"], "login", {"method": "microsoft"})
    return response


# ---------------------------------------------------------------- administrators' list (Settings page)
class Approve(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    display_name: str = Field(min_length=1, max_length=100)
    role: str
    link_username: str | None = Field(default=None, max_length=100)


class Change(BaseModel):
    role: str | None = None
    display_name: str | None = Field(default=None, min_length=1, max_length=100)


@admin_router.get("")
def list_approved(request: Request, user=Depends(require_admin)):
    return {
        "enabled": microsoft.enabled(),
        "redirect_uri": _redirect_uri(request),
        "roles": ROLES,
        "users": sso_users.list_all(),
        "accounts": sso_users.linkable_accounts(),
        "own_id": sso_users.own_approval_id(user["id"]),
    }


@admin_router.post("")
def approve(body: Approve, user=Depends(require_admin)):
    email = sso_users.clean_email(body.email)
    if not email:
        raise HTTPException(status_code=422, detail="Enter a valid email address.")
    if body.role not in ROLES:
        raise HTTPException(status_code=422, detail="Choose a role.")
    link = (body.link_username or "").strip() or None
    row = sso_users.add(email, body.display_name.strip(), body.role, user["id"], link)
    if row is None:
        raise HTTPException(status_code=409, detail="That email is already approved.")
    if row == "bad_link":
        raise HTTPException(status_code=422, detail="That account cannot be linked.")
    if row == "link_taken":
        raise HTTPException(status_code=409, detail="That account is already linked to another Microsoft email.")
    audit(user["id"], "sso_user_approved", {"email": email, "role": body.role, "linked_account": link})
    return row


@admin_router.patch("/{approval_id}")
def change(approval_id: int, body: Change, user=Depends(require_admin)):
    if approval_id == sso_users.own_approval_id(user["id"]):
        raise HTTPException(status_code=409, detail="You cannot change your own approval.")
    if body.role is not None and body.role not in ROLES:
        raise HTTPException(status_code=422, detail="Choose a role.")
    if not sso_users.update(approval_id, body.role, body.display_name.strip() if body.display_name else None):
        raise HTTPException(status_code=404, detail="That person was not found.")
    audit(user["id"], "sso_user_changed", {"approval_id": approval_id, "role": body.role})
    return {"ok": True}


@admin_router.delete("/{approval_id}")
def remove(approval_id: int, user=Depends(require_admin)):
    if approval_id == sso_users.own_approval_id(user["id"]):
        raise HTTPException(status_code=409, detail="You cannot remove your own approval.")
    email = sso_users.remove(approval_id)
    if email is None:
        raise HTTPException(status_code=404, detail="That person was not found.")
    audit(user["id"], "sso_user_removed", {"email": email})
    return {"removed": 1}
