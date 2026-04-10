from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import hash_password, verify_password, create_access_token
from app.models.user import User
from app.schemas.auth import RegisterRequest


class AuthError(Exception):
    def __init__(self, detail: str, status_code: int = 400):
        self.detail = detail
        self.status_code = status_code


async def register_user(db: AsyncSession, payload: RegisterRequest) -> tuple[User, str]:
    """Register a new user. Returns (user, access_token)."""
    result = await db.execute(select(User).where(User.email == payload.email))

    if result.scalar_one_or_none() is not None:
        raise AuthError("A user with this email already exists.", 409)

    user = User(
        email=payload.email,
        password_hash=hash_password(payload.password),
        first_name=payload.first_name,
        last_name=payload.last_name,
        company_name=payload.company_name,
    )

    db.add(user)
    await db.commit()
    await db.refresh(user)

    token = create_access_token(subject=str(user.id))

    return user, token


async def authenticate_user(db: AsyncSession, email: str, password: str) -> tuple[User, str]:
    """Authenticate a user by email/password. Returns (user, access_token)."""
    result = await db.execute(select(User).where(User.email == email))
    user = result.scalar_one_or_none()

    if user is None or not verify_password(password, user.password_hash):
        raise AuthError("Invalid email or password.", 401)

    if not user.is_active:
        raise AuthError("This account has been deactivated.", 403)

    user.last_login_at = datetime.now(timezone.utc)
    await db.commit()
    await db.refresh(user)

    token = create_access_token(subject=str(user.id))

    return user, token
