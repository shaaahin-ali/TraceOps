"""
Shared Security Dependencies
==============================
JWT validation and role checking as FastAPI dependencies.
"""

from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from jose import JWTError, jwt
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.database import get_db
from app.models import User, UserRole
from app.security.demo_users import DEMO_USERS

settings = get_settings()
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/auth/login")
_optional_oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/auth/login", auto_error=False)


_UNAUTHORIZED = HTTPException(
    status_code=status.HTTP_401_UNAUTHORIZED,
    detail="Invalid or expired credentials",
    headers={"WWW-Authenticate": "Bearer"},
)


def _demo_user(user_id: str) -> User | None:
    if not settings.demo_auth_active:
        return None
    for demo in DEMO_USERS.values():
        if demo["id"] == user_id:
            return User(id=demo["id"], name=demo["name"], email=demo["email"],
                        role=demo["role"], is_active=True)
    return None


async def _user_from_token(token: str, db: AsyncSession) -> User:
    try:
        payload = jwt.decode(token, settings.jwt_secret, algorithms=[settings.jwt_algorithm])
    except JWTError:
        raise _UNAUTHORIZED
    user_id = payload.get("sub")
    if not user_id:
        raise _UNAUTHORIZED

    demo = _demo_user(user_id)
    if demo:
        return demo

    try:
        user = (await db.execute(select(User).where(User.id == user_id))).scalar_one_or_none()
    except Exception:
        # Never fall back to "allow" when we cannot verify the account
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                            detail="Authentication backend unavailable")
    # Unknown or deactivated accounts are rejected even with a validly signed token
    if not user or not user.is_active:
        raise _UNAUTHORIZED
    return user


async def get_current_user(
    token: str = Depends(oauth2_scheme),
    db: AsyncSession = Depends(get_db),
) -> User:
    """Validate the JWT and return the account it belongs to."""
    return await _user_from_token(token, db)


async def get_optional_user(
    token: str | None = Depends(_optional_oauth2_scheme),
    db: AsyncSession = Depends(get_db),
) -> User | None:
    """Like get_current_user, but anonymous requests get None instead of 401."""
    return await _user_from_token(token, db) if token else None


def require_role(*roles: UserRole):
    """Dependency factory: requires the user to have one of the given roles."""
    async def check_role(current_user: User = Depends(get_current_user)) -> User:
        if current_user.role not in roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Requires role: {[r.value for r in roles]}"
            )
        return current_user
    return check_role


require_sre = require_role(UserRole.SRE, UserRole.ADMIN)
require_admin = require_role(UserRole.ADMIN)
