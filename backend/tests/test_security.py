import uuid
from datetime import timedelta

import pytest
from jose import JWTError

from app.core import security


def test_password_hash_roundtrip():
    hashed = security.hash_password("mySecurePassword123")
    assert hashed != "mySecurePassword123"
    assert security.verify_password("mySecurePassword123", hashed)
    assert not security.verify_password("wrong", hashed)


def test_jwt_roundtrip_and_types():
    uid = uuid.uuid4()
    access = security.decode_token(security.create_access_token(uid))
    refresh = security.decode_token(security.create_refresh_token(uid))
    assert access["sub"] == refresh["sub"] == str(uid)
    assert access["type"] == "access" and refresh["type"] == "refresh"


def test_tokens_issued_back_to_back_are_unique():
    uid = uuid.uuid4()
    tokens = {security.create_refresh_token(uid) for _ in range(20)}
    assert len(tokens) == 20


def test_tampered_and_expired_tokens_rejected():
    uid = uuid.uuid4()
    with pytest.raises(JWTError):
        security.decode_token(security.create_access_token(uid) + "tampered")
    with pytest.raises(JWTError):
        security.decode_token(security._create_token(uid, timedelta(seconds=-5), "access"))
