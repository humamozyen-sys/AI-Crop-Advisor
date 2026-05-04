from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.orm_models import Case, Feedback


async def build_pilot_metrics(db: AsyncSession) -> dict[str, Any]:
    total_result = await db.execute(select(func.count()).select_from(Case))
    total_cases: int = total_result.scalar_one() or 0

    if total_cases > 0:
        avg_result = await db.execute(select(func.avg(Case.top_confidence)))
        avg_confidence = round(float(avg_result.scalar_one() or 0.0), 2)

        esc_result = await db.execute(
            select(func.count()).where(Case.escalation_needed.is_(True))
        )
        escalation_rate = round((esc_result.scalar_one() or 0) / total_cases, 2)

        claude_result = await db.execute(
            select(func.count()).where(Case.claude_used.is_(True))
        )
        claude_rate = round((claude_result.scalar_one() or 0) / total_cases, 2)
    else:
        avg_confidence = 0.0
        escalation_rate = 0.0
        claude_rate = 0.0

    fb_total_result = await db.execute(select(func.count()).select_from(Feedback))
    feedback_count: int = fb_total_result.scalar_one() or 0

    if feedback_count > 0:
        improved_result = await db.execute(
            select(func.count()).where(Feedback.outcome == "improved")
        )
        improvement_rate = round((improved_result.scalar_one() or 0) / feedback_count, 2)
    else:
        improvement_rate = 0.0

    return {
        "total_cases": total_cases,
        "avg_top_confidence": avg_confidence,
        "escalation_rate": escalation_rate,
        "claude_usage_rate": claude_rate,
        "feedback_count": feedback_count,
        "improvement_rate": improvement_rate,
    }
