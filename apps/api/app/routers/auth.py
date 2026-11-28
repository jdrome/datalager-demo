"""Sign in, sign out, who am I, change password."""
import datetime as dt

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field

from .. import avatars, db, demo_pass, public_demo
from ..audit import audit
from ..config import settings
from ..deps import current_user
from ..ratelimit import FailureLimiter
from ..roles import landing_for, pages_for
from ..security import (
    create_pass_token,
    create_token,
    hash_password,
    spend_time_like_a_real_check,
    verify_password,
)

router = APIRouter()

# Failed sign-ins are counted per person-and-address and per address, to slow down password guessing.
_per_user = FailureLimiter(settings.login_max_failures, settings.login_window_minutes * 60)
_per_address = FailureLimiter(settings.login_max_failures * 4, settings.login_window_minutes * 60)
# Wrong presentation passes, counted per address. Correct ones are not counted: a whole room may share one address.
_pass_failures = FailureLimiter(10, settings.login_window_minutes * 60)


class LoginBody(BaseModel):
    username: str = Field(min_length=1, max_length=100)
    password: str = Field(min_length=1, max_length=200)


class PassBody(BaseModel):
    token: str = Field(min_length=1, max_length=200)


class ChangePasswordBody(BaseModel):
    current_password: str = Field(min_length=1, max_length=200)
    new_password: str = Field(min_length=10, max_length=200)


def public_user(user):
    return {
        "username": user["username"],
        "display_name": user["display_name"],
        "role": user["role"],
        "pages": pages_for(user["role"]),
        "landing": landing_for(user["role"]),
        # Changes whenever the picture does; null when the person has none (the page shows initials).
        "avatar_version": avatars.version(user["id"]),
        # True on the public portfolio demo: the web app hides Sign out and says the tickets are invented.
        "public_demo": settings.public_demo,
    }


def clear_login_limits():
    """Used by the tests."""
    _per_user.clear()
    _per_address.clear()
    _pass_failures.clear()


@router.post("/login")
def login(body: LoginBody, request: Request, response: Response):
    if settings.public_demo:
        public_demo.refuse_sign_in()
    address = request.client.host if request.client else "unknown"
    user_key = f"{address}|{body.username.strip().lower()}"
    if _per_user.blocked(user_key) or _per_address.blocked(address):
        audit(None, "login_blocked", {})
        raise HTTPException(status_code=429, detail="Too many failed sign-in attempts. Wait a few minutes and try again.")

    user = db.query_one(
        "SELECT id, username, display_name, role, active, password_hash "
        "FROM app_user WHERE lower(username) = lower(%s)",
        (body.username.strip(),),
    )

    ok = False
    if user and user["active"] and user["password_hash"]:
        ok = verify_password(user["password_hash"], body.password)
    else:
        spend_time_like_a_real_check(body.password)

    if not ok:
        # The typed username is NOT logged: people sometimes type a password into that box.
        _per_user.record(user_key)
        _per_address.record(address)
        audit(None, "login_failed", {"known_user": bool(user)})
        raise HTTPException(status_code=401, detail="Incorrect username or password")

    _per_user.reset(user_key)
    token = create_token(user["id"], settings.jwt_secret, settings.token_hours)
    response.set_cookie(
        key=settings.cookie_name,
        value=token,
        max_age=settings.token_hours * 3600,
        httponly=True,
        samesite="lax",
        secure=settings.cookie_secure,
        path="/",
    )
    audit(user["id"], "login")
    return public_user(user)


@router.post("/demo-pass")
def demo_pass_sign_in(body: PassBody, request: Request, response: Response):
    """Temporary presentation access (see demo_pass.py). Opens one dedicated, view-only, low-privilege account."""
    address = request.client.host if request.client else "unknown"
    if _pass_failures.blocked(address):
        raise HTTPException(status_code=429, detail="Too many attempts. Wait a few minutes and try again.")
    if not demo_pass.configured():
        raise HTTPException(status_code=410, detail=demo_pass.SIGNED_OUT_MESSAGE)  # switched off: same answer for any pass
    if not demo_pass.matches(body.token.strip()):
        _pass_failures.record(address)
        audit(None, "demo_pass_failed", {"why": "not valid"})
        raise HTTPException(status_code=403, detail="This access link is not valid.")
    if demo_pass.expired():
        audit(None, "demo_pass_failed", {"why": "expired"})
        raise HTTPException(status_code=410, detail=demo_pass.SIGNED_OUT_MESSAGE)
    user = demo_pass.audience_user()
    if user is None:
        audit(None, "demo_pass_failed", {"why": "account unavailable"})
        raise HTTPException(status_code=503, detail="Presentation access is not available right now.")

    token = create_pass_token(user["id"], settings.jwt_secret, settings.demo_pass_expires_at, demo_pass.SESSION_MAX_HOURS)
    seconds = int((min(settings.demo_pass_expires_at, dt.datetime.now(dt.timezone.utc) + dt.timedelta(hours=demo_pass.SESSION_MAX_HOURS))
                   - dt.datetime.now(dt.timezone.utc)).total_seconds())
    response.set_cookie(
        key=settings.cookie_name, value=token, max_age=max(seconds, 1), httponly=True, samesite="lax",
        secure=settings.cookie_secure, path="/",
    )
    audit(user["id"], "login", {"method": "demo_pass"})
    return public_user(user)


@router.post("/public-demo")
def public_demo_enter(response: Response):
    """Public portfolio demo (see public_demo.py): opens the view-only guest session with no sign-in. 404 when off."""
    if not settings.public_demo:
        raise HTTPException(status_code=404, detail="Not found")
    user = public_demo.guest_user()
    if user is None:
        raise HTTPException(status_code=503, detail="The demo is not available right now.")
    end = dt.datetime.now(dt.timezone.utc) + dt.timedelta(hours=public_demo.SESSION_HOURS)
    token = create_pass_token(user["id"], settings.jwt_secret, end, public_demo.SESSION_HOURS)
    response.set_cookie(
        key=settings.cookie_name, value=token, max_age=public_demo.SESSION_HOURS * 3600, httponly=True,
        samesite="lax", secure=settings.cookie_secure, path="/",
    )
    return public_user(user)  # not written to the audit log: anyone may open this page, any number of times


@router.post("/logout")
def logout(response: Response):
    response.delete_cookie(settings.cookie_name, path="/")
    return {"ok": True}


@router.get("/me")
def me(user=Depends(current_user)):
    return public_user(user)


@router.post("/change-password")
def change_password(body: ChangePasswordBody, user=Depends(current_user)):
    row = db.query_one("SELECT password_hash FROM app_user WHERE id = %s", (user["id"],))
    if not row or not row["password_hash"] or not verify_password(row["password_hash"], body.current_password):
        raise HTTPException(status_code=400, detail="Current password is incorrect")
    db.execute(
        "UPDATE app_user SET password_hash = %s WHERE id = %s",
        (hash_password(body.new_password), user["id"]),
    )
    audit(user["id"], "password_changed")
    return {"ok": True}
