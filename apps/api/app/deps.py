"""Shared request checks: who is signed in, and may they use this page?"""
from fastapi import Depends, HTTPException, Request

from . import db, demo_pass, public_demo
from .config import settings
from .roles import pages_for
from .security import decode_claims


def current_user(request: Request):
    token = request.cookies.get(settings.cookie_name)
    if not token:
        header = request.headers.get("authorization", "")
        if header.lower().startswith("bearer "):
            token = header[7:].strip()
    if not token:
        raise HTTPException(status_code=401, detail="Not signed in")

    claims = decode_claims(token, settings.jwt_secret)
    if claims is None:
        raise HTTPException(status_code=401, detail="Session expired, please sign in again")
    user_id = int(claims["sub"])

    user = db.query_one(
        "SELECT id, username, display_name, role, active FROM app_user WHERE id = %s",
        (user_id,),
    )
    if not user or not user["active"]:
        raise HTTPException(status_code=401, detail="Not signed in")
    if settings.public_demo:  # a public demo accepts only its own view-only guest sessions (public_demo.py)
        problem = public_demo.session_problem(user, claims, request)
        if problem:
            raise HTTPException(status_code=problem[0], detail=problem[1])
    elif claims.get("pass"):  # temporary presentation access: ends with the pass, and is view-only
        problem = demo_pass.session_problem(user, request)
        if problem:
            raise HTTPException(status_code=problem[0], detail=problem[1])
    return user


def require_page(page: str):
    """Dependency factory: allow the request only if the user's role may use `page`."""

    def check(user=Depends(current_user)):
        if page not in pages_for(user["role"]):
            raise HTTPException(status_code=403, detail="Your role cannot use this page")
        return user

    return check


def require_admin(user=Depends(current_user)):
    """Administrators only (managing who may sign in, for example)."""
    if user["role"] != "admin":
        raise HTTPException(status_code=403, detail="Administrators only")
    return user
