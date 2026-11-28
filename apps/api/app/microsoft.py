"""Microsoft sign-in ("Sign in with Microsoft"): the protocol steps, kept apart from the web routes.

This is the standard OpenID Connect "authorization code" flow with PKCE, for ONE Microsoft tenant (one organisation):

  1. We send the browser to Microsoft with a random `state`, `nonce` and a PKCE challenge.
  2. The person signs in at Microsoft (we never see their password).
  3. Microsoft sends the browser back with a one-time `code`.
  4. We swap the code (plus our client secret and the PKCE verifier) for an ID token, straight from Microsoft's server.
  5. We check the token's signature against Microsoft's published keys, and who/what/when it is for.

Everything that decides "is this really Microsoft saying this about this person" is in verify_id_token().
"""
import base64
import hashlib
import json
import re
import secrets
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

import jwt

from .config import settings

SCOPES = "openid profile email"
_GUID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
_HTTP_TIMEOUT = 10


class SignInError(Exception):
    """A sign-in that must not proceed. `code` is a short word the login page turns into a message."""

    def __init__(self, code: str, detail: str = ""):
        super().__init__(detail or code)
        self.code = code


def enabled() -> bool:
    return bool(
        settings.microsoft_client_id
        and settings.microsoft_client_secret
        and _GUID.match(settings.microsoft_tenant_id)  # the Directory (tenant) ID, not a domain name
    )


def issuer() -> str:
    return f"{settings.microsoft_authority}/{settings.microsoft_tenant_id}/v2.0"


def _b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def new_pkce():
    """A random secret kept in our cookie (the verifier) and its fingerprint sent to Microsoft (the challenge)."""
    verifier = secrets.token_urlsafe(64)
    return verifier, _b64(hashlib.sha256(verifier.encode()).digest())


def authorize_url(redirect_uri: str, state: str, nonce: str, challenge: str) -> str:
    query = urllib.parse.urlencode({
        "client_id": settings.microsoft_client_id,
        "response_type": "code",
        "redirect_uri": redirect_uri,
        "response_mode": "query",
        "scope": SCOPES,
        "state": state,
        "nonce": nonce,
        "code_challenge": challenge,
        "code_challenge_method": "S256",
        "prompt": "select_account",
    })
    return f"{settings.microsoft_authority}/{settings.microsoft_tenant_id}/oauth2/v2.0/authorize?{query}"


def _post_form(url: str, fields: dict) -> dict:
    request = urllib.request.Request(
        url, data=urllib.parse.urlencode(fields).encode(),
        headers={"Content-Type": "application/x-www-form-urlencoded", "Accept": "application/json"},
    )
    try:
        with urllib.request.urlopen(request, timeout=_HTTP_TIMEOUT) as response:  # noqa: S310 - fixed https URL
            return json.loads(response.read())
    except (urllib.error.URLError, ValueError, OSError) as exc:
        raise SignInError("failed", f"token request failed: {type(exc).__name__}") from exc


def _get_json(url: str) -> dict:
    try:
        with urllib.request.urlopen(url, timeout=_HTTP_TIMEOUT) as response:  # noqa: S310 - fixed https URL
            return json.loads(response.read())
    except (urllib.error.URLError, ValueError, OSError) as exc:
        raise SignInError("failed", f"key request failed: {type(exc).__name__}") from exc


def exchange_code(code: str, redirect_uri: str, verifier: str) -> str:
    """Swap the one-time code for an ID token, directly with Microsoft. Returns the raw ID token."""
    reply = _post_form(
        f"{settings.microsoft_authority}/{settings.microsoft_tenant_id}/oauth2/v2.0/token",
        {
            "client_id": settings.microsoft_client_id,
            "client_secret": settings.microsoft_client_secret,
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": redirect_uri,
            "code_verifier": verifier,
        },
    )
    token = reply.get("id_token")
    if not isinstance(token, str):
        raise SignInError("failed", "Microsoft did not return an ID token")
    return token


# Microsoft's public signing keys, cached for an hour (they rotate slowly).
_keys_lock = threading.Lock()
_keys = {"at": 0.0, "by_kid": {}}


def fetch_keys() -> dict:
    return _get_json(f"{settings.microsoft_authority}/{settings.microsoft_tenant_id}/discovery/v2.0/keys")


def _signing_key(kid: str):
    with _keys_lock:
        stale = time.time() - _keys["at"] > 3600
        if stale or kid not in _keys["by_kid"]:
            if time.time() - _keys["at"] > 30 or stale:  # at most one refresh per 30 seconds
                _keys["by_kid"] = {k["kid"]: k for k in fetch_keys().get("keys", []) if "kid" in k}
                _keys["at"] = time.time()
        jwk = _keys["by_kid"].get(kid)
    if jwk is None:
        raise SignInError("failed", "unknown signing key")
    return jwt.PyJWK(jwk).key


def clear_key_cache():
    with _keys_lock:
        _keys["at"] = 0.0
        _keys["by_kid"] = {}


def verify_id_token(id_token: str, nonce: str) -> dict:
    """Return the token's claims, or raise SignInError. Checks signature, issuer, audience, expiry, tenant, nonce."""
    try:
        header = jwt.get_unverified_header(id_token)
        if header.get("alg") != "RS256" or not header.get("kid"):
            raise SignInError("failed", "unexpected token type")
        claims = jwt.decode(
            id_token,
            _signing_key(header["kid"]),
            algorithms=["RS256"],
            audience=settings.microsoft_client_id,
            issuer=issuer(),
            leeway=60,
            options={"require": ["exp", "iat", "iss", "aud", "sub"]},
        )
    except SignInError:
        raise
    except jwt.ExpiredSignatureError as exc:
        raise SignInError("expired", "token expired") from exc
    except jwt.PyJWTError as exc:
        raise SignInError("failed", f"token rejected: {type(exc).__name__}") from exc

    if claims.get("tid", "").lower() != settings.microsoft_tenant_id:
        raise SignInError("failed", "wrong tenant")
    if not secrets.compare_digest(str(claims.get("nonce", "")), nonce):
        raise SignInError("failed", "nonce mismatch")
    return claims
