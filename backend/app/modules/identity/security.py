import hashlib
import secrets
import time
from collections import defaultdict, deque
from datetime import UTC, datetime, timedelta
from threading import Lock
from uuid import UUID

import jwt
from fastapi import HTTPException, status
from pwdlib import PasswordHash

from app.core.config import Settings

password_hash = PasswordHash.recommended()
DUMMY_PASSWORD_HASH = password_hash.hash(secrets.token_urlsafe(32))


def validate_password(value: str) -> str:
    if not 12 <= len(value) <= 128:
        raise ValueError("Password must contain between 12 and 128 characters.")
    return value


def hash_password(value: str) -> str:
    validate_password(value)
    return password_hash.hash(value)


def verify_password(value: str, hashed: str) -> bool:
    try:
        return password_hash.verify(value, hashed)
    except ValueError, TypeError:
        return False


def make_refresh_token() -> str:
    return secrets.token_urlsafe(32)


def hash_refresh_token(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _secret(settings: Settings) -> str:
    if len(settings.jwt_secret.encode("utf-8")) < 32:
        raise RuntimeError("JWT_SECRET must contain at least 32 random bytes.")
    return settings.jwt_secret


def create_access_token(
    user_id: UUID, session_id: UUID, token_version: int, settings: Settings
) -> str:
    now = datetime.now(UTC)
    return jwt.encode(
        {
            "sub": str(user_id),
            "sid": str(session_id),
            "token_version": token_version,
            "iat": now,
            "exp": now + timedelta(seconds=settings.access_token_lifetime_seconds),
            "iss": settings.jwt_issuer,
            "aud": settings.jwt_audience,
        },
        _secret(settings),
        algorithm="HS256",
    )


def decode_access_token(token: str, settings: Settings) -> dict:
    try:
        return jwt.decode(
            token,
            _secret(settings),
            algorithms=["HS256"],
            issuer=settings.jwt_issuer,
            audience=settings.jwt_audience,
            options={"require": ["sub", "sid", "token_version", "iat", "exp"]},
        )
    except (jwt.PyJWTError, RuntimeError, ValueError) as error:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED) from error


class LoginRateLimiter:
    def __init__(self, limit: int = 5, window_seconds: int = 900) -> None:
        self.limit = limit
        self.window_seconds = window_seconds
        self._failures: dict[str, deque[float]] = defaultdict(deque)
        self._lock = Lock()

    def check(self, *keys: str) -> None:
        with self._lock:
            now = time.monotonic()
            for key in list(self._failures):
                failures = self._failures[key]
                while failures and now - failures[0] >= self.window_seconds:
                    failures.popleft()
                if not failures:
                    del self._failures[key]
            if any(len(self._failures.get(key, ())) >= self.limit for key in keys):
                raise HTTPException(status_code=429)
            if len(self._failures) + len(keys) > 10000:
                raise HTTPException(status_code=429)
            for key in keys:
                self._failures[key].append(now)

    def failed(self, *keys: str) -> None:
        pass  # check reserves the attempt before asynchronous database work.

    def succeeded(self, *keys: str) -> None:
        with self._lock:
            for key in keys:
                if self._failures.get(key):
                    self._failures[key].pop()
