from uuid import uuid4

import pytest
from fastapi import HTTPException

from app.core.config import Settings
from app.modules.identity.security import (
    LoginRateLimiter,
    create_access_token,
    decode_access_token,
    hash_password,
    verify_password,
)


def test_password_hash_and_verification():
    hashed = hash_password("synthetic password 123")
    assert hashed.startswith("$argon2id$")
    assert verify_password("synthetic password 123", hashed)
    assert not verify_password("wrong password", hashed)


def test_jwt_validation_and_weak_secret_rejection():
    config = Settings(jwt_secret="a" * 64, _env_file=None)
    token = create_access_token(uuid4(), uuid4(), 1, config)
    assert decode_access_token(token, config)["token_version"] == 1
    with pytest.raises(HTTPException):
        decode_access_token(token + "tampered", config)
    with pytest.raises(RuntimeError):
        create_access_token(uuid4(), uuid4(), 1, Settings(jwt_secret="short"))


def test_limiter_reserves_inflight_attempts():
    limiter = LoginRateLimiter()
    for _ in range(5):
        limiter.check("identifier:test", "ip:test")
    with pytest.raises(HTTPException) as error:
        limiter.check("identifier:test", "ip:test")
    assert error.value.status_code == 429
