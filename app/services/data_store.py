"""
data_store.py

Two responsibilities:
  1. Sync loaders for static JSON config files (KB, regions, suppliers, scope).
     These are read once at startup and held in memory by the services that use them.

  2. Async DB helpers (SQLAlchemy) for mutable data: cases, images, feedback.
     All DB functions accept an AsyncSession injected via FastAPI's Depends(get_db).
"""

import json
import logging
from datetime import datetime
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

logger = logging.getLogger(__name__)

_BASE_DIR = Path(__file__).resolve().parents[1]
_DATA_DIR = _BASE_DIR / "data"


# ── Static JSON loaders (sync, call once at startup) ─────────────────────────

def _load_json(path: Path) -> Any:
    with path.open("r", encoding="utf-8") as fh:
        return json.load(fh)


def load_kb() -> list[dict[str, Any]]:
    return _load_json(_DATA_DIR / "agronomy_kb.json")


def load_regions() -> dict[str, Any]:
    return _load_json(_DATA_DIR / "regions.json")


def load_suppliers() -> list[dict[str, Any]]:
    return _load_json(_DATA_DIR / "suppliers.json")


def load_scope() -> dict[str, Any]:
    return _load_json(_DATA_DIR / "mvp_scope.json")


# ── Async DB helpers ──────────────────────────────────────────────────────────

async def create_case(
    db: AsyncSession,
    *,
    case_id: str,
    crop: str,
    district: str,
    language: str,
    description: str,
    top_confidence: float,
    escalation_needed: bool,
    claude_used: bool,
) -> None:
    from app.orm_models import Case

    case = Case(
        id=case_id,
        timestamp=datetime.utcnow(),
        crop=crop,
        district=district,
        language=language,
        description=description,
        top_confidence=top_confidence,
        escalation_needed=escalation_needed,
        claude_used=claude_used,
    )
    db.add(case)
    await db.flush()  # write to DB within the open transaction; commit happens in get_db
    logger.info("Case created: %s (crop=%s, district=%s)", case_id, crop, district)


async def create_image_record(
    db: AsyncSession,
    *,
    case_id: str,
    original_filename: str,
    storage_key: str,
    content_type: str,
    size_bytes: int,
) -> None:
    from app.orm_models import Image

    img = Image(
        case_id=case_id,
        original_filename=original_filename,
        storage_key=storage_key,
        content_type=content_type,
        size_bytes=size_bytes,
    )
    db.add(img)
    await db.flush()


async def append_feedback(
    db: AsyncSession,
    *,
    case_id: str,
    outcome: str,
    notes: str | None,
) -> None:
    from app.orm_models import Feedback

    fb = Feedback(
        case_id=case_id,
        outcome=outcome,
        notes=notes,
        timestamp=datetime.utcnow(),
    )
    db.add(fb)
    await db.flush()
    logger.info("Feedback recorded for case %s: %s", case_id, outcome)


async def read_cases(db: AsyncSession) -> list[dict[str, Any]]:
    from app.orm_models import Case

    result = await db.execute(select(Case).order_by(Case.timestamp.desc()))
    rows = result.scalars().all()
    return [
        {
            "case_id": r.id,
            "timestamp": r.timestamp.isoformat(),
            "crop": r.crop,
            "district": r.district,
            "top_confidence": r.top_confidence,
            "escalation_needed": r.escalation_needed,
        }
        for r in rows
    ]


async def create_user_conversation(
    db: AsyncSession,
    *,
    user_id: str,
    thread_id: str,
    title: str,
    crop: str | None = None,
    district: str | None = None,
    description: str | None = None,
    language: str | None = None,
    case_id: str | None = None,
) -> None:
    from app.orm_models import UserConversation

    conv = UserConversation(
        user_id=user_id,
        thread_id=thread_id,
        title=title[:200],
        crop=crop,
        district=district,
        description=description,
        language=language,
        case_id=case_id,
    )
    db.add(conv)
    await db.flush()
    logger.info("UserConversation recorded: user=%s thread=%s", user_id, thread_id)


async def get_user_conversations(db: AsyncSession, user_id: str) -> list[dict[str, Any]]:
    from app.orm_models import Image, UserConversation

    result = await db.execute(
        select(UserConversation)
        .where(UserConversation.user_id == user_id)
        .order_by(UserConversation.created_at.desc())
    )
    rows = result.scalars().all()

    output = []
    for r in rows:
        image_urls: list[str] = []
        if r.case_id:
            imgs = await db.execute(select(Image).where(Image.case_id == r.case_id))
            image_urls = [f"/images/{img.storage_key}" for img in imgs.scalars().all()]
        output.append({
            "thread_id": r.thread_id,
            "title": r.title,
            "created_at": r.created_at.isoformat(),
            "crop": r.crop,
            "district": r.district,
            "description": r.description,
            "language": r.language,
            "image_urls": image_urls,
        })
    return output


async def read_feedback(db: AsyncSession) -> list[dict[str, Any]]:
    from app.orm_models import Feedback

    result = await db.execute(select(Feedback).order_by(Feedback.timestamp.desc()))
    rows = result.scalars().all()
    return [
        {
            "case_id": r.case_id,
            "outcome": r.outcome,
            "notes": r.notes,
            "timestamp": r.timestamp.isoformat(),
        }
        for r in rows
    ]
