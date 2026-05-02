import logging
import os
from collections.abc import AsyncGenerator

from dotenv import load_dotenv
from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase

load_dotenv()

logger = logging.getLogger(__name__)

DATABASE_URL = os.getenv(
    "DATABASE_URL",
    "sqlite+aiosqlite:///./app/storage/app.db",
)

# connect_args only needed for SQLite to enable WAL mode (safe concurrent reads)
_connect_args = {"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {}

engine = create_async_engine(
    DATABASE_URL,
    echo=False,
    connect_args=_connect_args,
)


def db_runtime_info() -> dict[str, str | int | None]:
    """
    Return non-sensitive info about the currently configured DB connection.
    Useful for verifying whether the running app is pointed at SQLite or Postgres.
    """
    url = engine.url
    return {
        "drivername": url.drivername,
        "backend": url.get_backend_name(),
        "database": url.database,
        "host": url.host,
        "port": url.port,
        "safe_url": url.render_as_string(hide_password=True),
    }

AsyncSessionLocal = async_sessionmaker(
    engine,
    expire_on_commit=False,
    class_=AsyncSession,
)


class Base(DeclarativeBase):
    pass


def _add_missing_columns_sync(conn) -> None:
    """Add new columns to existing tables that predate schema changes."""
    from sqlalchemy import text

    conv_cols = ("crop", "district", "description", "language", "case_id")

    if DATABASE_URL.startswith("sqlite"):
        result = conn.execute(text("PRAGMA table_info(user_conversations)"))
        existing = {row[1] for row in result}
        for col in conv_cols:
            if col not in existing:
                conn.execute(text(f"ALTER TABLE user_conversations ADD COLUMN {col} TEXT"))

        result = conn.execute(text("PRAGMA table_info(users)"))
        existing = {row[1] for row in result}
        if "name" not in existing:
            conn.execute(text("ALTER TABLE users ADD COLUMN name VARCHAR(255)"))
    else:
        # PostgreSQL: ADD COLUMN IF NOT EXISTS is safe to run every startup
        for col in conv_cols:
            conn.execute(text(
                f"ALTER TABLE user_conversations ADD COLUMN IF NOT EXISTS {col} TEXT"
            ))
        conn.execute(text("ALTER TABLE users ADD COLUMN IF NOT EXISTS name VARCHAR(255)"))


async def init_db() -> None:
    """Create all tables. Call once at application startup."""
    # Import here so ORM models are registered on Base before create_all.
    import app.orm_models  # noqa: F401

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        await conn.run_sync(_add_missing_columns_sync)
    logger.info("Database tables verified / created.")


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    """FastAPI dependency — yields a scoped async session per request."""
    async with AsyncSessionLocal() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
