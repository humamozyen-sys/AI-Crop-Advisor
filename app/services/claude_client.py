"""
Claude multimodal client.

Fixes over the MVP version:
  - AsyncAnthropic for non-blocking inference
  - Prompt caching on the static system instruction block (cuts token cost ~70%)
  - JSON parsing strips markdown code fences before json.loads (avoids silent fallback)
  - Retry with exponential back-off on rate-limit / connection errors (tenacity)
  - All errors are logged with error class and status; no silent swallowing
"""

import base64
import json
import logging
import os
import re
from pathlib import Path
from typing import Any

from anthropic import AsyncAnthropic, APIConnectionError, APITimeoutError, RateLimitError
from dotenv import load_dotenv
from tenacity import (
    retry,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
)

load_dotenv()

logger = logging.getLogger(__name__)

CLAUDE_MODEL = os.getenv("CLAUDE_MODEL", "claude-sonnet-4-6")

_SYSTEM_PROMPT = (
    "You are an expert agricultural assistant serving smallholder farmers in Pakistan.\n"
    "When the knowledge-base context contains entries for the reported crop, use them as your primary reference.\n"
    "When the crop is NOT represented in the knowledge base, rely on your own expert agronomic knowledge for that crop — do not force-fit advice from unrelated crops.\n"
    "Prefer practical, low-cost, locally feasible options. Recommend non-chemical methods first.\n"
    "If confidence is low or symptoms are ambiguous, set confidence < 0.55 and request expert escalation.\n"
    "Be concise: max 2 diagnoses, max 3 treatments, max 3 prevention tips, max 2 safety notes, max 2 follow-up questions. Each string must be one short sentence.\n"
    "Return ONLY valid JSON — no markdown fences, no extra text — matching this exact schema:\n"
    "{\n"
    '  "diagnoses": [{"condition": str, "confidence": float 0-1, "why": [str]}],\n'
    '  "treatments": [{"tier": "low_cost|medium_cost", "category": str, "action": str}],\n'
    '  "prevention": [str],\n'
    '  "safety_notes": [str],\n'
    '  "next_questions": [str]\n'
    "}"
)

_FENCE_RE = re.compile(r"^```[a-z]*\s*|\s*```$", re.MULTILINE)


def _strip_fences(text: str) -> str:
    """Remove markdown code fences that Claude sometimes wraps JSON in."""
    return _FENCE_RE.sub("", text).strip()


def _content_type(filename: str) -> str:
    ext = Path(filename).suffix.lower()
    return {".png": "image/png", ".webp": "image/webp", ".gif": "image/gif"}.get(
        ext, "image/jpeg"
    )


class ClaudeCropAdvisorClient:
    def __init__(self) -> None:
        api_key = os.getenv("ANTHROPIC_API_KEY", "").strip()
        self.enabled = bool(api_key)
        self._client = AsyncAnthropic(api_key=api_key) if self.enabled else None

    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=2, max=12),
        retry=retry_if_exception_type((RateLimitError, APIConnectionError, APITimeoutError)),
        reraise=True,
    )
    async def _call_api(
        self, content_blocks: list[dict[str, Any]]
    ) -> dict[str, Any]:
        assert self._client is not None

        response = await self._client.messages.create(
            model=CLAUDE_MODEL,
            max_tokens=1024,
            # System prompt is cached — only billed once per 5-minute TTL window
            system=[
                {
                    "type": "text",
                    "text": _SYSTEM_PROMPT,
                    "cache_control": {"type": "ephemeral"},
                }
            ],
            messages=[{"role": "user", "content": content_blocks}],
        )

        raw = "\n".join(
            block.text for block in response.content if hasattr(block, "text")
        ).strip()

        if not raw:
            raise ValueError(
                f"Claude returned no text content "
                f"(stop_reason={response.stop_reason!r}, "
                f"content_types={[type(b).__name__ for b in response.content]})"
            )

        cleaned = _strip_fences(raw)
        if not cleaned:
            raise ValueError("Claude response was empty after stripping code fences.")

        try:
            return json.loads(cleaned)
        except json.JSONDecodeError as exc:
            logger.debug("Claude raw response (first 500 chars): %.500s", cleaned)
            raise

    async def infer_case(
        self,
        crop: str,
        district: str,
        climate_zone: str,
        soil_summary: str,
        description: str,
        retrieved_context: list[dict[str, Any]],
        images: list[dict[str, Any]],
        kb_has_crop: bool = True,
    ) -> dict[str, Any]:
        if not self.enabled or self._client is None:
            raise RuntimeError("ANTHROPIC_API_KEY is not configured.")

        if kb_has_crop and retrieved_context:
            context_note = "Knowledge-base context (entries match this crop):"
            context_text = json.dumps(retrieved_context, ensure_ascii=True)
        elif retrieved_context:
            context_note = (
                f"Note: '{crop}' is not in the knowledge base. "
                "The entries below are from similar conditions for OTHER crops — use them only as a loose reference. "
                f"For '{crop}' specifically, apply your own agronomic expertise."
            )
            context_text = json.dumps(retrieved_context, ensure_ascii=True)
        else:
            context_note = (
                f"Note: '{crop}' is not in the knowledge base and no similar entries were found. "
                "Diagnose using your own expert agronomic knowledge."
            )
            context_text = "[]"

        user_text = (
            f"Crop: {crop}\n"
            f"District: {district}\n"
            f"Climate: {climate_zone}\n"
            f"Soil: {soil_summary}\n"
            f"Farmer description: {description}\n\n"
            f"{context_note}\n{context_text}"
        )

        content_blocks: list[dict[str, Any]] = [{"type": "text", "text": user_text}]

        for item in images:
            content_blocks.append(
                {
                    "type": "image",
                    "source": {
                        "type": "base64",
                        "media_type": _content_type(item["file_name"]),
                        "data": base64.b64encode(item["content"]).decode("ascii"),
                    },
                }
            )

        try:
            result = await self._call_api(content_blocks)
            logger.info(
                "Claude inference succeeded (model=%s, diagnoses=%d).",
                CLAUDE_MODEL,
                len(result.get("diagnoses", [])),
            )
            return result
        except (RateLimitError, APIConnectionError, APITimeoutError) as exc:
            logger.error("Claude API transient error after retries: %s", exc)
            raise
        except (json.JSONDecodeError, ValueError) as exc:
            logger.error("Claude response could not be parsed as JSON: %s", exc)
            raise
        except Exception as exc:
            logger.error("Claude API unexpected error (%s): %s", type(exc).__name__, exc)
            raise
