import os

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import select

from harmony_core.models import (
    DEFAULT_TENANT_ID,
    Membership,
    Tenant,
    TenantSettings,
    User,
)

from ..auth import AuthContext, create_token, hash_password, verify_password
from ..deps import Auth
from ..rate_limit import (
    check_login_lock,
    clear_login_attempts,
    client_ip,
    record_login_failure,
)

router = APIRouter(prefix="/auth", tags=["auth"])


class Credentials(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    mfa_code: str | None = Field(default=None, min_length=6, max_length=6)


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    email: str
    role: str


@router.post("/register", status_code=201, response_model=TokenResponse)
async def register(body: Credentials, request: Request):
    async with request.app.state.db() as session:
        async with session.begin():
            existing = (
                await session.execute(select(User).where(User.email == body.email))
            ).scalar_one_or_none()
            if existing:
                raise HTTPException(409, "an account with this email already exists")
            # Scaffold: everyone joins the default tenant as a member. Host-based
            # tenant resolution arrives with custom domains (TASKS.md phase 2).
            #
            # First run: a freshly deployed stack has no tenant at all. It used
            # to answer 503 here — the web app served, and nobody could get in
            # until an operator shelled into the container and ran the seed
            # script. Create the tenant instead, and make the first account an
            # admin so the deployment is reachable from the browser alone.
            #
            # Deliberately NOT seeding an admin with a default password: a
            # shipped credential is a worse exposure than a first-run window,
            # and this way the founder's own password is the only one that ever
            # exists. Register immediately after deploying.
            tenant = await session.get(Tenant, DEFAULT_TENANT_ID)
            if tenant is None:
                tenant = Tenant(
                    id=DEFAULT_TENANT_ID, slug="harmony", name="Harmony Capital"
                )
                session.add(tenant)
                session.add(
                    TenantSettings(
                        tenant_id=DEFAULT_TENANT_ID, brand_name="Harmony Capital"
                    )
                )
                await session.flush()
            claimed = (
                await session.execute(
                    select(Membership.user_id)
                    .where(Membership.tenant_id == tenant.id)
                    .limit(1)
                )
            ).first()
            # Single-operator: registration is a first-run door, not a signup
            # form. It stays open while nobody has claimed the deployment — so
            # a fresh stack can still onboard itself from the browser, which is
            # the fix bug #20 exists for — and closes the moment an account
            # exists. A system that can place trades should not present an
            # unauthenticated way to create accounts.
            #
            # HARMONY_OPEN_REGISTRATION=1 reopens it. That is for a dev stack
            # that wants several real accounts; a deployment leaves it unset.
            if claimed and os.environ.get("HARMONY_OPEN_REGISTRATION") != "1":
                raise HTTPException(
                    403,
                    "registration is closed — this deployment already has an "
                    "operator. Set HARMONY_OPEN_REGISTRATION=1 to reopen it.",
                )
            role = "member" if claimed else "admin"
            user = User(email=body.email, password_hash=hash_password(body.password))
            session.add(user)
            await session.flush()
            session.add(Membership(tenant_id=tenant.id, user_id=user.id, role=role))
            ctx = AuthContext(user_id=user.id, tenant_id=tenant.id, role=role)
    return TokenResponse(access_token=create_token(ctx), email=body.email, role=role)


@router.post("/login", response_model=TokenResponse)
async def login(body: Credentials, request: Request):
    redis = request.app.state.redis
    ip = client_ip(request)
    # PS-F: brute-force lockout check BEFORE any credential work
    await check_login_lock(redis, body.email, ip)
    async with request.app.state.db() as session:
        user = (
            await session.execute(select(User).where(User.email == body.email))
        ).scalar_one_or_none()
        if user is None or not verify_password(body.password, user.password_hash):
            await record_login_failure(redis, body.email, ip)
            raise HTTPException(401, "invalid email or password")
        if not user.is_active:
            raise HTTPException(403, "account disabled")
        if user.mfa_enabled:
            import pyotp

            from ..crypto import decrypt_secret

            if not body.mfa_code:
                raise HTTPException(401, "mfa_required")  # not a failure — needs 2nd factor
            totp = pyotp.TOTP(decrypt_secret(user.mfa_secret))
            if not totp.verify(body.mfa_code, valid_window=1):
                await record_login_failure(redis, body.email, ip)
                raise HTTPException(401, "invalid MFA code")
        membership = (
            await session.execute(
                select(Membership).where(Membership.user_id == user.id)
            )
        ).scalars().first()
        if membership is None:
            raise HTTPException(403, "no tenant membership")
        ctx = AuthContext(
            user_id=user.id, tenant_id=membership.tenant_id, role=membership.role
        )
    await clear_login_attempts(redis, body.email, ip)  # clean slate on success
    return TokenResponse(access_token=create_token(ctx), email=user.email, role=ctx.role)


# ── TOTP MFA (Phase 12) ─────────────────────────────────────────────────


class MFACode(BaseModel):
    code: str = Field(min_length=6, max_length=6)


@router.post("/mfa/setup")
async def mfa_setup(auth: Auth, request: Request):
    """Generate a pending TOTP secret; shown once, activated by /mfa/enable."""
    import pyotp

    from ..crypto import encrypt_secret

    secret = pyotp.random_base32()
    async with request.app.state.db() as session:
        async with session.begin():
            user = await session.get(User, auth.user_id)
            if user is None:
                raise HTTPException(401, "user no longer exists")
            if user.mfa_enabled:
                raise HTTPException(409, "MFA is already enabled — disable it first")
            user.mfa_secret = encrypt_secret(secret)
            email = user.email
    return {
        "secret": secret,
        "otpauth_uri": pyotp.TOTP(secret).provisioning_uri(
            name=email, issuer_name="Harmony Capital"
        ),
    }


@router.post("/mfa/enable", status_code=204)
async def mfa_enable(body: MFACode, auth: Auth, request: Request):
    import pyotp

    from ..crypto import decrypt_secret

    async with request.app.state.db() as session:
        async with session.begin():
            user = await session.get(User, auth.user_id)
            if user is None or user.mfa_secret is None:
                raise HTTPException(409, "run /mfa/setup first")
            if not pyotp.TOTP(decrypt_secret(user.mfa_secret)).verify(
                body.code, valid_window=1
            ):
                raise HTTPException(401, "invalid MFA code")
            user.mfa_enabled = True


@router.post("/mfa/disable", status_code=204)
async def mfa_disable(body: MFACode, auth: Auth, request: Request):
    import pyotp

    from ..crypto import decrypt_secret

    async with request.app.state.db() as session:
        async with session.begin():
            user = await session.get(User, auth.user_id)
            if user is None or not user.mfa_enabled:
                raise HTTPException(409, "MFA is not enabled")
            if not pyotp.TOTP(decrypt_secret(user.mfa_secret)).verify(
                body.code, valid_window=1
            ):
                raise HTTPException(401, "invalid MFA code")
            user.mfa_enabled = False
            user.mfa_secret = None


@router.get("/me")
async def me(auth: Auth, request: Request):
    async with request.app.state.db() as session:
        user = await session.get(User, auth.user_id)
        if user is None:
            raise HTTPException(401, "user no longer exists")
    return {
        "id": str(user.id),
        "email": user.email,
        "display_name": user.display_name,
        "tenant_id": str(auth.tenant_id),
        "role": auth.role,
        "mfa_enabled": user.mfa_enabled,
    }
