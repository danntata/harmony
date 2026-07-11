"""Self-hosted auth: argon2 password hashing + HS256 JWTs.

Amended from the original Clerk plan (TASKS.md phase 2, rule 6): keeps the
stack free of external-account blockers and fully in Docker. The dependency
surface (AuthContext) is provider-agnostic, so swapping in Clerk/Better Auth
later means replacing decode_token with JWKS verification — nothing else.
MFA lands in Phase 12 hardening.
"""

import os
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

import jwt
from pwdlib import PasswordHash

_pwd = PasswordHash.recommended()  # argon2id

JWT_ALG = "HS256"
TOKEN_TTL = timedelta(hours=24)


def _secret() -> str:
    return os.environ["JWT_SECRET"]


def hash_password(plain: str) -> str:
    return _pwd.hash(plain)


def verify_password(plain: str, hashed: str) -> bool:
    return _pwd.verify(plain, hashed)


@dataclass(frozen=True)
class AuthContext:
    user_id: uuid.UUID
    tenant_id: uuid.UUID
    role: str


def create_token(ctx: AuthContext) -> str:
    now = datetime.now(timezone.utc)
    return jwt.encode(
        {
            "sub": str(ctx.user_id),
            "tid": str(ctx.tenant_id),
            "role": ctx.role,
            "iat": now,
            "exp": now + TOKEN_TTL,
        },
        _secret(),
        algorithm=JWT_ALG,
    )


def decode_token(token: str) -> AuthContext:
    payload = jwt.decode(token, _secret(), algorithms=[JWT_ALG])
    return AuthContext(
        user_id=uuid.UUID(payload["sub"]),
        tenant_id=uuid.UUID(payload["tid"]),
        role=payload["role"],
    )
