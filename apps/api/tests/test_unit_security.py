"""Pure checks (no database): password hashing and sign-in tokens."""
import datetime as dt

import jwt

from app import security

SECRET = "a-test-secret-that-is-at-least-32-characters-long"


def test_password_round_trip():
    hashed = security.hash_password("correct horse battery")
    assert hashed != "correct horse battery"
    assert security.verify_password(hashed, "correct horse battery")
    assert not security.verify_password(hashed, "wrong password")


def test_verify_never_raises_on_garbage_hash():
    assert security.verify_password("not-a-hash", "anything") is False


def test_token_round_trip():
    token = security.create_token(42, SECRET, hours=1)
    assert security.decode_token(token, SECRET) == 42


def test_token_signed_with_another_secret_is_rejected():
    token = security.create_token(42, "another-secret-another-secret-another-secret", hours=1)
    assert security.decode_token(token, SECRET) is None


def test_expired_token_is_rejected():
    past = dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=2)
    token = jwt.encode({"sub": "42", "iat": past, "exp": past + dt.timedelta(hours=1)}, SECRET, algorithm="HS256")
    assert security.decode_token(token, SECRET) is None


def test_unsigned_token_is_rejected():
    token = jwt.encode({"sub": "42"}, key=None, algorithm="none")
    assert security.decode_token(token, SECRET) is None


def test_tampered_token_is_rejected():
    token = security.create_token(42, SECRET, hours=1)
    assert security.decode_token(token[:-3] + "abc", SECRET) is None


def test_garbage_is_rejected():
    assert security.decode_token("", SECRET) is None
    assert security.decode_token("a.b.c", SECRET) is None
