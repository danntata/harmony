from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import select

from harmony_core.models import DEFAULT_TENANT_ID, Membership, Tenant, User

from ..auth import AuthContext, create_token, hash_password, verify_password
from ..deps import Auth

router = APIRouter(prefix="/auth", tags=["auth"])


class Credentials(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)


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
            tenant = await session.get(Tenant, DEFAULT_TENANT_ID)
            if tenant is None:
                raise HTTPException(503, "default tenant missing — run the seed script")
            user = User(email=body.email, password_hash=hash_password(body.password))
            session.add(user)
            await session.flush()
            session.add(
                Membership(tenant_id=tenant.id, user_id=user.id, role="member")
            )
            ctx = AuthContext(user_id=user.id, tenant_id=tenant.id, role="member")
    return TokenResponse(access_token=create_token(ctx), email=body.email, role="member")


@router.post("/login", response_model=TokenResponse)
async def login(body: Credentials, request: Request):
    async with request.app.state.db() as session:
        user = (
            await session.execute(select(User).where(User.email == body.email))
        ).scalar_one_or_none()
        if user is None or not verify_password(body.password, user.password_hash):
            raise HTTPException(401, "invalid email or password")
        if not user.is_active:
            raise HTTPException(403, "account disabled")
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
    return TokenResponse(access_token=create_token(ctx), email=user.email, role=ctx.role)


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
    }
