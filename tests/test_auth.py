"""
Auth endpoint tests — covers all six auth routes.

Positive cases: happy-path flows that must return success.
Negative cases: invalid input, wrong credentials, missing auth — must return the correct
                error status code.
"""

import pytest
import pytest_asyncio
from datetime import datetime, timedelta
from sqlalchemy import select

from app.orm_models import OTPCode, User
from app.services.auth import hash_password


# ── POST /api/v1/auth/signup ──────────────────────────────────────────────────

class TestSignup:
    # Positive ─────────────────────────────────────────────────────────────────

    async def test_success_returns_201_and_message(self, client):
        resp = await client.post(
            "/api/v1/auth/signup",
            json={"email": "newuser@example.com", "password": "Password1"},
        )
        assert resp.status_code == 201
        assert "Verification code sent" in resp.json()["message"]

    async def test_email_stored_as_lowercase(self, client, db):
        await client.post(
            "/api/v1/auth/signup",
            json={"email": "UPPER@Example.COM", "password": "Password1"},
        )
        result = await db.execute(select(User).where(User.email == "upper@example.com"))
        assert result.scalar_one_or_none() is not None

    async def test_new_user_is_not_verified(self, client, db):
        await client.post(
            "/api/v1/auth/signup",
            json={"email": "check@example.com", "password": "Password1"},
        )
        result = await db.execute(select(User).where(User.email == "check@example.com"))
        user = result.scalar_one_or_none()
        assert user is not None
        assert user.is_verified is False

    # Negative ─────────────────────────────────────────────────────────────────

    async def test_duplicate_email_returns_400(self, client, verified_user):
        resp = await client.post(
            "/api/v1/auth/signup",
            json={"email": verified_user.email, "password": "Password1"},
        )
        assert resp.status_code == 400
        assert "already registered" in resp.json()["detail"]

    async def test_password_too_short_returns_400(self, client):
        resp = await client.post(
            "/api/v1/auth/signup",
            json={"email": "x@test.com", "password": "Ab1"},
        )
        assert resp.status_code == 400

    async def test_password_only_letters_returns_400(self, client):
        resp = await client.post(
            "/api/v1/auth/signup",
            json={"email": "x@test.com", "password": "NoDigitsHere"},
        )
        assert resp.status_code == 400
        assert "letter" in resp.json()["detail"].lower() or "number" in resp.json()["detail"].lower()

    async def test_password_only_digits_returns_400(self, client):
        resp = await client.post(
            "/api/v1/auth/signup",
            json={"email": "x@test.com", "password": "12345678"},
        )
        assert resp.status_code == 400

    async def test_password_exceeds_max_length_returns_400(self, client):
        resp = await client.post(
            "/api/v1/auth/signup",
            json={"email": "x@test.com", "password": "A1" + "x" * 200},
        )
        assert resp.status_code == 400


# ── POST /api/v1/auth/verify-email ───────────────────────────────────────────

class TestVerifyEmail:
    # Positive ─────────────────────────────────────────────────────────────────

    async def test_valid_otp_returns_token(self, client, unverified_user_with_otp):
        user, code = unverified_user_with_otp
        resp = await client.post(
            "/api/v1/auth/verify-email",
            json={"email": user.email, "code": code},
        )
        assert resp.status_code == 200
        data = resp.json()
        assert "access_token" in data
        assert data["token_type"] == "bearer"

    # Negative ─────────────────────────────────────────────────────────────────

    async def test_wrong_code_returns_400(self, client, unverified_user_with_otp):
        user, _ = unverified_user_with_otp
        resp = await client.post(
            "/api/v1/auth/verify-email",
            json={"email": user.email, "code": "000000"},
        )
        assert resp.status_code == 400
        assert "Invalid" in resp.json()["detail"]

    async def test_unknown_email_returns_404(self, client):
        resp = await client.post(
            "/api/v1/auth/verify-email",
            json={"email": "ghost@test.com", "code": "123456"},
        )
        assert resp.status_code == 404

    async def test_already_verified_user_returns_400(self, client, verified_user):
        resp = await client.post(
            "/api/v1/auth/verify-email",
            json={"email": verified_user.email, "code": "123456"},
        )
        assert resp.status_code == 400
        assert "already verified" in resp.json()["detail"]

    async def test_expired_otp_returns_400(self, client, db):
        user = User(email="expired@test.com", hashed_password=hash_password("Password1"))
        db.add(user)
        await db.flush()
        otp = OTPCode(
            user_id=user.id,
            code="999999",
            expires_at=datetime.utcnow() - timedelta(hours=1),  # already expired
        )
        db.add(otp)
        await db.commit()

        resp = await client.post(
            "/api/v1/auth/verify-email",
            json={"email": user.email, "code": "999999"},
        )
        assert resp.status_code == 400
        assert "expired" in resp.json()["detail"].lower()


# ── POST /api/v1/auth/login ───────────────────────────────────────────────────

class TestLogin:
    # Positive ─────────────────────────────────────────────────────────────────

    async def test_correct_credentials_return_token(self, client, verified_user):
        resp = await client.post(
            "/api/v1/auth/login",
            json={"email": verified_user.email, "password": "Password1"},
        )
        assert resp.status_code == 200
        assert "access_token" in resp.json()
        assert resp.json()["token_type"] == "bearer"

    async def test_login_email_is_case_insensitive(self, client, verified_user):
        resp = await client.post(
            "/api/v1/auth/login",
            json={"email": verified_user.email.upper(), "password": "Password1"},
        )
        assert resp.status_code == 200

    # Negative ─────────────────────────────────────────────────────────────────

    async def test_wrong_password_returns_401(self, client, verified_user):
        resp = await client.post(
            "/api/v1/auth/login",
            json={"email": verified_user.email, "password": "WrongPass1"},
        )
        assert resp.status_code == 401
        assert "Invalid" in resp.json()["detail"]

    async def test_unknown_email_returns_401(self, client):
        resp = await client.post(
            "/api/v1/auth/login",
            json={"email": "nobody@test.com", "password": "Password1"},
        )
        assert resp.status_code == 401

    async def test_unverified_user_returns_403(self, client, db):
        user = User(
            email="notverified@test.com",
            hashed_password=hash_password("Password1"),
            is_verified=False,
        )
        db.add(user)
        await db.commit()

        resp = await client.post(
            "/api/v1/auth/login",
            json={"email": user.email, "password": "Password1"},
        )
        assert resp.status_code == 403
        assert "not verified" in resp.json()["detail"].lower()


# ── GET /api/v1/auth/me ───────────────────────────────────────────────────────

class TestGetMe:
    # Positive ─────────────────────────────────────────────────────────────────

    async def test_returns_user_info(self, client, verified_user, auth_headers):
        resp = await client.get("/api/v1/auth/me", headers=auth_headers)
        assert resp.status_code == 200
        data = resp.json()
        assert data["email"] == verified_user.email
        assert data["is_verified"] is True
        assert "id" in data

    # Negative ─────────────────────────────────────────────────────────────────

    async def test_no_token_returns_401(self, client):
        resp = await client.get("/api/v1/auth/me")
        assert resp.status_code == 401

    async def test_invalid_token_returns_401(self, client):
        resp = await client.get(
            "/api/v1/auth/me",
            headers={"Authorization": "Bearer not.a.valid.token"},
        )
        assert resp.status_code == 401

    async def test_malformed_bearer_returns_401(self, client):
        resp = await client.get(
            "/api/v1/auth/me",
            headers={"Authorization": "Token somevalue"},
        )
        assert resp.status_code == 401


# ── PUT /api/v1/auth/me ───────────────────────────────────────────────────────

class TestUpdateProfile:
    # Positive ─────────────────────────────────────────────────────────────────

    async def test_update_name_success(self, client, auth_headers):
        resp = await client.put(
            "/api/v1/auth/me",
            json={"name": "Ali Khan"},
            headers=auth_headers,
        )
        assert resp.status_code == 200
        assert resp.json()["message"] == "Profile updated."

    async def test_name_with_leading_whitespace_is_trimmed(self, client, db, verified_user, auth_headers):
        resp = await client.put(
            "/api/v1/auth/me",
            json={"name": "  Tariq  "},
            headers=auth_headers,
        )
        assert resp.status_code == 200
        await db.refresh(verified_user)
        assert verified_user.name == "Tariq"

    # Negative ─────────────────────────────────────────────────────────────────

    async def test_blank_name_returns_400(self, client, auth_headers):
        resp = await client.put(
            "/api/v1/auth/me",
            json={"name": "   "},
            headers=auth_headers,
        )
        assert resp.status_code == 400

    async def test_name_too_long_returns_400(self, client, auth_headers):
        resp = await client.put(
            "/api/v1/auth/me",
            json={"name": "A" * 256},
            headers=auth_headers,
        )
        assert resp.status_code == 400

    async def test_no_auth_returns_401(self, client):
        resp = await client.put("/api/v1/auth/me", json={"name": "Ali"})
        assert resp.status_code == 401


# ── PUT /api/v1/auth/password ─────────────────────────────────────────────────

class TestUpdatePassword:
    # Positive ─────────────────────────────────────────────────────────────────

    async def test_change_password_success(self, client, auth_headers):
        resp = await client.put(
            "/api/v1/auth/password",
            json={"current_password": "Password1", "new_password": "NewPass2"},
            headers=auth_headers,
        )
        assert resp.status_code == 200
        assert "updated" in resp.json()["message"].lower()

    async def test_can_login_after_password_change(self, client, verified_user, auth_headers):
        await client.put(
            "/api/v1/auth/password",
            json={"current_password": "Password1", "new_password": "NewPass2"},
            headers=auth_headers,
        )
        login_resp = await client.post(
            "/api/v1/auth/login",
            json={"email": verified_user.email, "password": "NewPass2"},
        )
        assert login_resp.status_code == 200

    # Negative ─────────────────────────────────────────────────────────────────

    async def test_wrong_current_password_returns_400(self, client, auth_headers):
        resp = await client.put(
            "/api/v1/auth/password",
            json={"current_password": "WrongPass1", "new_password": "NewPass2"},
            headers=auth_headers,
        )
        assert resp.status_code == 400
        assert "incorrect" in resp.json()["detail"].lower()

    async def test_weak_new_password_returns_400(self, client, auth_headers):
        resp = await client.put(
            "/api/v1/auth/password",
            json={"current_password": "Password1", "new_password": "tooshort"},
            headers=auth_headers,
        )
        assert resp.status_code == 400

    async def test_no_auth_returns_401(self, client):
        resp = await client.put(
            "/api/v1/auth/password",
            json={"current_password": "Password1", "new_password": "NewPass2"},
        )
        assert resp.status_code == 401
