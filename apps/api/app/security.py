"""Password hashing (Argon2) and sign-in tokens (JWT)."""
import datetime as dt

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

_hasher = PasswordHasher()
_DUMMY_HASH = _hasher.hash("not-a-real-password")


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password_hash: str, password: str) -> bool:
    try:
        return _hasher.verify(password_hash, password)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def spend_time_like_a_real_check(password: str) -> None:
    """Used when the username is unknown, so a wrong username takes as long as a wrong password."""
    verify_password(_DUMMY_HASH, password)


def create_token(user_id: int, secret: str, hours: int) -> str:
    now = dt.datetime.now(dt.timezone.utc)
    claims = {"sub": str(user_id), "iat": now, "exp": now + dt.timedelta(hours=hours)}
    return jwt.encode(claims, secret, algorithm="HS256")


def decode_token(token: str, secret: str):
    """Return the user id inside a valid, unexpired token, otherwise None."""
    try:
        claims = jwt.decode(token, secret, algorithms=["HS256"])
        return int(claims["sub"])
    except (jwt.PyJWTError, KeyError, ValueError):
        return None


def create_pass_token(user_id: int, secret: str, expires_at: dt.datetime, max_hours: int) -> str:
    """A sign-in token for temporary presentation access. It never outlives the pass (or max_hours)."""
    now = dt.datetime.now(dt.timezone.utc)
    end = min(expires_at, now + dt.timedelta(hours=max_hours))
    claims = {"sub": str(user_id), "iat": now, "exp": end, "pass": True}
    return jwt.encode(claims, secret, algorithm="HS256")


def decode_claims(token: str, secret: str):
    """Return the claims of a valid, unexpired token (with a usable `sub`), otherwise None."""
    try:
        claims = jwt.decode(token, secret, algorithms=["HS256"])
        int(claims["sub"])
        return claims
    except (jwt.PyJWTError, KeyError, ValueError, TypeError):
        return None
