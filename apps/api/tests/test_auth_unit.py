import uuid

import pytest

pytest.importorskip("jwt")


@pytest.fixture(autouse=True)
def jwt_secret(monkeypatch):
    monkeypatch.setenv("JWT_SECRET", "test-secret")


def test_password_hash_roundtrip():
    from harmony_api.auth import hash_password, verify_password

    hashed = hash_password("correct horse battery staple")
    assert hashed != "correct horse battery staple"
    assert verify_password("correct horse battery staple", hashed)
    assert not verify_password("wrong password", hashed)


def test_token_roundtrip():
    from harmony_api.auth import AuthContext, create_token, decode_token

    ctx = AuthContext(
        user_id=uuid.uuid4(), tenant_id=uuid.uuid4(), role="member"
    )
    decoded = decode_token(create_token(ctx))
    assert decoded == ctx


def test_tampered_token_rejected():
    import jwt as pyjwt

    from harmony_api.auth import AuthContext, create_token, decode_token

    token = create_token(
        AuthContext(user_id=uuid.uuid4(), tenant_id=uuid.uuid4(), role="member")
    )
    with pytest.raises(pyjwt.PyJWTError):
        decode_token(token[:-2] + "xx")
