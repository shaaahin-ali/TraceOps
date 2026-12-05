"""
Authentication Endpoints
=========================
JWT-based authentication with role-based access control.
"""

import hmac
import uuid
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, EmailStr
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.core.config import get_settings
from app.models import User, UserRole
from app.security.demo_users import DEMO_USERS
from app.security.dependencies import get_optional_user

import structlog
logger = structlog.get_logger(__name__)

from jose import jwt
import bcrypt


class PasswordContext:
    @staticmethod
    def hash(password: str) -> str:
        pwd_bytes = password.encode("utf-8")[:72]
        salt = bcrypt.gensalt()
        return bcrypt.hashpw(pwd_bytes, salt).decode("utf-8")

    @staticmethod
    def verify(plain: str, hashed: str) -> bool:
        try:
            return bcrypt.checkpw(plain.encode("utf-8")[:72], hashed.encode("utf-8"))
        except Exception:
            return False


router = APIRouter()
settings = get_settings()
pwd_context = PasswordContext()
_DUMMY_HASH = pwd_context.hash("timing-equalizer")


class RegisterRequest(BaseModel):
    name: str
    email: str
    password: str
    role: str = "USER"


class LoginRequest(BaseModel):
    email: str
    password: str


class AuthResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user_id: str
    name: str
    email: str
    role: str


def create_token(user_id: str, role: str) -> str:
    expire = datetime.now(timezone.utc) + timedelta(minutes=settings.jwt_expire_minutes)
    return jwt.encode(
        {"sub": user_id, "role": role, "exp": expire},
        settings.jwt_secret,
        algorithm=settings.jwt_algorithm,
    )


def _auth_response(user_id: str, name: str, email: str, role) -> AuthResponse:
    role_val = role.value if hasattr(role, "value") else role
    return AuthResponse(
        access_token=create_token(user_id, role_val),
        user_id=user_id, name=name, email=email, role=role_val,
    )


@router.get("/config")
async def auth_config():
    """Public flags the login page needs (e.g. whether to offer demo sign-in)."""
    return {"demo_enabled": settings.demo_auth_active}


@router.post("/register", response_model=AuthResponse, status_code=201)
async def register(
    data: RegisterRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User | None = Depends(get_optional_user),
):
    role_str = (data.role or "USER").upper().strip()
    if role_str in ("DEVELOPER", "DEV"):
        role_str = "USER"
    try:
        user_role = UserRole(role_str)
    except ValueError:
        raise HTTPException(status_code=400, detail="Unknown role")

    # Anyone may create a normal account; only an admin may hand out higher roles
    if user_role != UserRole.USER and (current_user is None or current_user.role != UserRole.ADMIN):
        raise HTTPException(status_code=403, detail="Only an admin can grant that role")

    email = data.email.lower().strip()
    user_id = str(uuid.uuid4())

    try:
        if email in DEMO_USERS:
            raise HTTPException(status_code=400, detail="Email already registered")
        result = await db.execute(select(User).where(User.email == email))
        if result.scalar_one_or_none():
            raise HTTPException(status_code=400, detail="Email already registered")

        user = User(
            id=user_id,
            name=data.name,
            email=email,
            password_hash=pwd_context.hash(data.password),
            role=user_role,
        )
        db.add(user)
        await db.commit()
        await db.refresh(user)
        return _auth_response(user.id, user.name, user.email, user.role)
    except HTTPException:
        raise
    except Exception as exc:
        logger.warning("auth.register.db_error", error=str(exc))
        raise HTTPException(status_code=503, detail="Database unavailable. Account was not created.")


@router.post("/demo", response_model=AuthResponse)
async def demo_login(role: str = "sre"):
    """1-click demo sign-in. Supports ?role=sre or ?role=dev or ?role=admin."""
    if not settings.demo_auth_active:
        raise HTTPException(status_code=404, detail="Demo sign-in is disabled")
    if role.lower() in ("dev", "developer", "user"):
        demo = DEMO_USERS["dev@roottrace.dev"]
    elif role.lower() == "admin":
        demo = DEMO_USERS["admin@roottrace.dev"]
    else:
        demo = DEMO_USERS["sre@roottrace.dev"]
    return _auth_response(demo["id"], demo["name"], demo["email"], demo["role"])


@router.post("/login", response_model=AuthResponse)
async def login(data: LoginRequest, db: AsyncSession = Depends(get_db)):
    email = data.email.lower().strip()

    # Demo accounts: only with their own password, and only when demo mode is on
    demo = DEMO_USERS.get(email) if settings.demo_auth_active else None
    if demo:
        if data.password and hmac.compare_digest(data.password.encode(), demo["password"].encode()):
            return _auth_response(demo["id"], demo["name"], demo["email"], demo["role"])
        raise HTTPException(status_code=401, detail="Invalid credentials")

    try:
        user = (await db.execute(select(User).where(User.email == email))).scalar_one_or_none()
    except Exception:
        # Fail closed: an unreachable database must never mean "let everyone in"
        raise HTTPException(status_code=503, detail="Authentication backend unavailable")

    if user is None:
        # Spend comparable time so response timing doesn't reveal which emails exist
        pwd_context.verify(data.password, _DUMMY_HASH)
        raise HTTPException(status_code=401, detail="Invalid credentials")
    if not user.is_active or not pwd_context.verify(data.password, user.password_hash):
        raise HTTPException(status_code=401, detail="Invalid credentials")
    return _auth_response(user.id, user.name, user.email, user.role)
