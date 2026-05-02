"""
Auth endpoints: signup, email OTP verification, login, current user.
"""

import random
import string
from datetime import datetime, timedelta, timezone
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import get_db
from app.models import LoginRequest, SignupRequest, TokenResponse, UpdatePasswordRequest, UpdateProfileRequest, UserInfo, VerifyEmailRequest
from app.orm_models import OTPCode, User
from app.services.auth import (
    create_access_token,
    hash_password,
    require_current_user,
    verify_password,
)
from app.services.email_service import send_otp_email

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])

OTP_EXPIRY_MINUTES = 10
MIN_PASSWORD_LENGTH = 8
MAX_PASSWORD_LENGTH = 128
MAX_PASSWORD_BYTES = 256


def _generate_otp() -> str:
    return "".join(random.choices(string.digits, k=6))


def _validate_signup_password(password: str) -> None:
    if len(password) < MIN_PASSWORD_LENGTH:
        raise HTTPException(
            status_code=400,
            detail=f"Password must be at least {MIN_PASSWORD_LENGTH} characters.",
        )
    if len(password) > MAX_PASSWORD_LENGTH:
        raise HTTPException(
            status_code=400,
            detail=f"Password must be at most {MAX_PASSWORD_LENGTH} characters.",
        )
    if len(password.encode("utf-8")) > MAX_PASSWORD_BYTES:
        raise HTTPException(
            status_code=400,
            detail="Password is too long (in bytes). Please use fewer characters.",
        )
    if not any(c.isalpha() for c in password) or not any(c.isdigit() for c in password):
        raise HTTPException(
            status_code=400,
            detail="Password must include at least one letter and one number.",
        )


@router.post("/signup", status_code=status.HTTP_201_CREATED)
async def signup(
    payload: SignupRequest,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict:
    """Create a new unverified account and send an OTP to the given email."""
    email = payload.email.strip().lower()

    existing = await db.execute(select(User).where(User.email == email))
    if existing.scalar_one_or_none() is not None:
        raise HTTPException(status_code=400, detail="Email already registered.")

    _validate_signup_password(payload.password)

    user = User(email=email, hashed_password=hash_password(payload.password))
    db.add(user)
    await db.flush()  # get user.id before committing

    code = _generate_otp()
    expires = datetime.utcnow() + timedelta(minutes=OTP_EXPIRY_MINUTES)
    otp = OTPCode(user_id=user.id, code=code, expires_at=expires)
    db.add(otp)

    # Commit user + OTP before sending email so an SMTP error can't roll back the
    # account creation (the user would receive the email but find no record to verify).
    await db.commit()

    await send_otp_email(email, code)
    return {"message": f"Verification code sent to {email}."}


@router.post("/verify-email", response_model=TokenResponse)
async def verify_email(
    payload: VerifyEmailRequest,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> TokenResponse:
    """Verify the OTP sent during signup and return a JWT."""
    email = payload.email.strip().lower()
    if not email:
        raise HTTPException(status_code=400, detail="Email is required.")

    result = await db.execute(select(User).where(User.email == email))
    user = result.scalar_one_or_none()
    if user is None:
        raise HTTPException(status_code=404, detail="User not found.")
    if user.is_verified:
        raise HTTPException(status_code=400, detail="Email already verified. Please log in.")

    now = datetime.now(timezone.utc)
    otp_result = await db.execute(
        select(OTPCode)
        .where(OTPCode.user_id == user.id, OTPCode.used == False)
        .order_by(OTPCode.created_at.desc())
    )
    otp = otp_result.scalars().first()

    if otp is None or otp.code != payload.code:
        raise HTTPException(status_code=400, detail="Invalid verification code.")

    # Make expires_at timezone-aware for comparison
    expires = otp.expires_at
    if expires.tzinfo is None:
        expires = expires.replace(tzinfo=timezone.utc)
    if now > expires:
        raise HTTPException(status_code=400, detail="Verification code has expired.")

    otp.used = True
    user.is_verified = True

    return TokenResponse(access_token=create_access_token(user.id))


@router.post("/login", response_model=TokenResponse)
async def login(
    payload: LoginRequest,
    db: Annotated[AsyncSession, Depends(get_db)],
) -> TokenResponse:
    """Validate email + password and return a JWT."""
    email = payload.email.strip().lower()

    result = await db.execute(select(User).where(User.email == email))
    user = result.scalar_one_or_none()

    if user is None or not verify_password(payload.password, user.hashed_password):
        raise HTTPException(status_code=401, detail="Invalid email or password.")
    if not user.is_verified:
        raise HTTPException(status_code=403, detail="Email not verified. Please check your inbox.")

    return TokenResponse(access_token=create_access_token(user.id))


@router.get("/me", response_model=UserInfo)
async def me(current_user: Annotated[User, Depends(require_current_user)]) -> UserInfo:
    return UserInfo(
        id=current_user.id,
        email=current_user.email,
        name=current_user.name,
        is_verified=current_user.is_verified,
    )


@router.put("/me")
async def update_profile(
    payload: UpdateProfileRequest,
    current_user: Annotated[User, Depends(require_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict:
    name = payload.name.strip()
    if not name:
        raise HTTPException(status_code=400, detail="Name cannot be empty.")
    if len(name) > 255:
        raise HTTPException(status_code=400, detail="Name is too long.")
    current_user.name = name
    await db.commit()
    return {"message": "Profile updated."}


@router.put("/password")
async def update_password(
    payload: UpdatePasswordRequest,
    current_user: Annotated[User, Depends(require_current_user)],
    db: Annotated[AsyncSession, Depends(get_db)],
) -> dict:
    if not verify_password(payload.current_password, current_user.hashed_password):
        raise HTTPException(status_code=400, detail="Current password is incorrect.")
    _validate_signup_password(payload.new_password)
    current_user.hashed_password = hash_password(payload.new_password)
    await db.commit()
    return {"message": "Password updated successfully."}
