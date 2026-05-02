"""
Shared test fixtures.

Isolation strategy:
  - In-memory SQLite with StaticPool (single shared connection) so the `db`
    fixture and API request sessions all read/write the same data.
  - `get_db` dependency overridden to use the test engine.
  - httpx 0.28 ASGITransport does NOT trigger the FastAPI lifespan, so app.state
    is populated manually in the `client` fixture instead.
  - DiagnosisService uses a MagicMock retriever — no Ollama / ChromaDB needed.
  - ClaudeCropAdvisorClient.infer_case raises RuntimeError; DiagnosisService
    catches it and falls back to the deterministic scoring path.
  - send_otp_email patched to AsyncMock (no SMTP needed).
"""

import pytest
import pytest_asyncio
from datetime import datetime, timedelta
from unittest.mock import AsyncMock, MagicMock, patch
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker, AsyncSession
from sqlalchemy.pool import StaticPool
from httpx import AsyncClient, ASGITransport

from app.db import Base, get_db
from app.main import app
from app.orm_models import OTPCode, User
from app.services.auth import create_access_token, hash_password
from app.services.data_store import load_regions, load_scope
from app.services.diagnosis import DiagnosisService
from app.services.storage import LocalStorageBackend

_TEST_DB_URL = "sqlite+aiosqlite:///:memory:"
_test_engine = create_async_engine(
    _TEST_DB_URL,
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)
_TestSession = async_sessionmaker(_test_engine, expire_on_commit=False, class_=AsyncSession)

# KB entry used by all diagnosis tests (wheat leaf rust)
MOCK_KB_ENTRY = {
    "id": "test_wheat_rust",
    "crop": "wheat",
    "condition": "leaf_rust",
    "symptoms": ["orange-brown pustules on leaves", "yellow lower leaves"],
    "risk_climate": ["semi_arid", "arid", "humid", "sub_humid"],
    "treatments": [
        {"type": "low_cost", "category": "fungicide", "action": "Apply sulphur dust at 25 kg/acre"},
        {"type": "medium_cost", "category": "fungicide", "action": "Spray propiconazole 25EC at 500 ml/acre"},
    ],
    "prevention": ["Use resistant variety", "Rotate crops annually"],
    "safety_notes": ["Wear gloves when applying chemicals"],
}


async def _get_test_db():
    """Override for get_db: yields a session backed by the in-memory test engine."""
    async with _TestSession() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise


# ── Session-level DB setup ────────────────────────────────────────────────────

@pytest_asyncio.fixture(scope="session", autouse=True)
async def _init_test_db():
    async with _test_engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    yield
    async with _test_engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
    await _test_engine.dispose()


# ── Per-test cleanup ──────────────────────────────────────────────────────────

@pytest_asyncio.fixture(autouse=True)
async def _clean_tables():
    """Delete all rows after every test to ensure a clean state."""
    yield
    async with _test_engine.begin() as conn:
        for table in reversed(Base.metadata.sorted_tables):
            await conn.execute(table.delete())


# ── DB session fixture ────────────────────────────────────────────────────────

@pytest_asyncio.fixture
async def db():
    async with _TestSession() as session:
        yield session


# ── HTTP client fixture ───────────────────────────────────────────────────────

@pytest_asyncio.fixture
async def client(tmp_path):
    """
    AsyncClient wired to the FastAPI app.

    Because httpx 0.28 ASGITransport does not fire the ASGI lifespan,
    app.state is populated here directly so every endpoint works as
    if the server had started normally.
    """
    # Build a DiagnosisService with a mock retriever (no Ollama needed)
    mock_retriever = MagicMock()
    mock_retriever.query.return_value = [MOCK_KB_ENTRY]

    app.state.scope = load_scope()
    app.state.regions = load_regions()
    app.state.storage = LocalStorageBackend(str(tmp_path / "images"))
    app.state.conversation_graph = None  # PostgreSQL not available in tests
    app.state.diagnosis_service = DiagnosisService(retriever=mock_retriever)

    app.dependency_overrides[get_db] = _get_test_db

    with (
        patch(
            "app.services.claude_client.ClaudeCropAdvisorClient.infer_case",
            new_callable=AsyncMock,
            side_effect=RuntimeError("Claude disabled in tests"),
        ),
        patch("app.services.email_service.send_otp_email", new_callable=AsyncMock),
    ):
        # raise_app_exceptions=False so unhandled server errors become 500
        # responses rather than re-raising in test context.
        async with AsyncClient(
            transport=ASGITransport(app=app, raise_app_exceptions=False),
            base_url="http://test",
        ) as ac:
            yield ac

    app.dependency_overrides.clear()


# ── Auth helper fixtures ──────────────────────────────────────────────────────

@pytest_asyncio.fixture
async def verified_user(db):
    """Pre-created verified user with password 'Password1'."""
    user = User(
        email="farmer@test.com",
        hashed_password=hash_password("Password1"),
        is_verified=True,
    )
    db.add(user)
    await db.commit()
    return user


@pytest_asyncio.fixture
async def auth_headers(verified_user):
    """Authorization header for the verified test user."""
    token = create_access_token(verified_user.id)
    return {"Authorization": f"Bearer {token}"}


@pytest_asyncio.fixture
async def unverified_user_with_otp(db):
    """Unverified user with an active OTP code '123456'."""
    user = User(
        email="pending@test.com",
        hashed_password=hash_password("Password1"),
        is_verified=False,
    )
    db.add(user)
    await db.flush()
    otp = OTPCode(
        user_id=user.id,
        code="123456",
        expires_at=datetime.utcnow() + timedelta(minutes=10),
    )
    db.add(otp)
    await db.commit()
    return user, "123456"
