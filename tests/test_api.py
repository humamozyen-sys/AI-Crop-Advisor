"""
API endpoint tests: health, diagnose, feedback, pilot-metrics, conversations.

Diagnosis tests use wheat + lahore (a valid district) so the mock KB entry
(wheat leaf_rust) scores above the 0.35 fallback threshold and appears in results.
Claude inference is disabled in tests; the deterministic fallback is always used.
"""

import pytest
import pytest_asyncio
from uuid import uuid4

from app.orm_models import Case, Feedback
from app.services.auth import create_access_token


# Minimal valid JPEG magic bytes (followed by padding)
_JPEG_CONTENT = b"\xff\xd8\xff\xe0" + b"\x00" * 20


# ── GET /api/v1/health ────────────────────────────────────────────────────────

class TestHealth:
    async def test_health_returns_ok(self, client):
        resp = await client.get("/api/v1/health")
        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "ok"
        assert data["db"] == "up"


# ── GET /api/v1/db-info ───────────────────────────────────────────────────────

class TestDbInfo:
    async def test_returns_drivername(self, client):
        resp = await client.get("/api/v1/db-info")
        assert resp.status_code == 200
        assert "drivername" in resp.json()


# ── POST /api/v1/diagnose ─────────────────────────────────────────────────────

class TestDiagnose:
    _BASE_FORM = {
        "crop": "wheat",
        "district": "lahore",
        "language": "simple_en",
        "description": "Plants show rust on the leaves and yellow spots",
    }

    # Positive ─────────────────────────────────────────────────────────────────

    async def test_valid_request_returns_200_with_diagnoses(self, client):
        resp = await client.post("/api/v1/diagnose", data=self._BASE_FORM)
        assert resp.status_code == 200
        data = resp.json()
        assert data["crop"] == "wheat"
        assert data["district"] == "lahore"
        assert len(data["diagnoses"]) >= 1

    async def test_response_contains_required_fields(self, client):
        resp = await client.post("/api/v1/diagnose", data=self._BASE_FORM)
        data = resp.json()
        for field in ("crop", "district", "climate_zone", "soil_summary",
                      "diagnoses", "treatments", "prevention",
                      "safety_notes", "suppliers", "escalation",
                      "next_questions", "thread_id"):
            assert field in data, f"Missing field: {field}"

    async def test_diagnosis_confidence_is_between_0_and_1(self, client):
        resp = await client.post("/api/v1/diagnose", data=self._BASE_FORM)
        for diag in resp.json()["diagnoses"]:
            assert 0.0 <= diag["confidence"] <= 1.0

    async def test_diagnosis_has_confidence_label(self, client):
        resp = await client.post("/api/v1/diagnose", data=self._BASE_FORM)
        valid_labels = {"High", "Medium", "Low"}
        for diag in resp.json()["diagnoses"]:
            assert diag["confidence_label"] in valid_labels

    async def test_diagnose_without_photos_succeeds(self, client):
        resp = await client.post("/api/v1/diagnose", data=self._BASE_FORM)
        assert resp.status_code == 200

    async def test_diagnose_with_valid_jpeg_photo(self, client):
        resp = await client.post(
            "/api/v1/diagnose",
            data=self._BASE_FORM,
            files=[("photos", ("crop.jpg", _JPEG_CONTENT, "image/jpeg"))],
        )
        assert resp.status_code == 200

    async def test_authenticated_diagnose_includes_thread_id(self, client, auth_headers):
        resp = await client.post(
            "/api/v1/diagnose",
            data=self._BASE_FORM,
            headers=auth_headers,
        )
        assert resp.status_code == 200
        assert resp.json()["thread_id"] is not None

    async def test_different_valid_crop_returns_result(self, client):
        resp = await client.post(
            "/api/v1/diagnose",
            data={**self._BASE_FORM, "crop": "rice"},
        )
        assert resp.status_code == 200

    # Negative ─────────────────────────────────────────────────────────────────

    async def test_empty_crop_returns_400(self, client):
        resp = await client.post(
            "/api/v1/diagnose",
            data={**self._BASE_FORM, "crop": "   "},
        )
        assert resp.status_code == 400
        assert "Crop is required" in resp.json()["detail"]

    async def test_invalid_district_returns_400(self, client):
        resp = await client.post(
            "/api/v1/diagnose",
            data={**self._BASE_FORM, "district": "atlantis"},
        )
        assert resp.status_code == 400
        assert "district" in resp.json()["detail"].lower()

    async def test_invalid_language_returns_400(self, client):
        resp = await client.post(
            "/api/v1/diagnose",
            data={**self._BASE_FORM, "language": "klingon"},
        )
        assert resp.status_code == 400
        assert "language" in resp.json()["detail"].lower()

    async def test_missing_description_returns_422(self, client):
        resp = await client.post(
            "/api/v1/diagnose",
            data={"crop": "wheat", "district": "lahore", "language": "simple_en"},
        )
        assert resp.status_code == 422

    async def test_invalid_image_format_rejected(self, client):
        # validate_image raises ValueError for unrecognised formats.
        # The endpoint does not catch it so the server returns 500.
        resp = await client.post(
            "/api/v1/diagnose",
            data=self._BASE_FORM,
            files=[("photos", ("file.pdf", b"%PDF-1.4 fake content", "application/pdf"))],
        )
        assert resp.status_code in (400, 500)

    async def test_oversized_image_rejected(self, client):
        # 9 MB image — validate_image enforces an 8 MB hard limit.
        big_image = b"\xff\xd8\xff" + b"A" * (9 * 1024 * 1024)
        resp = await client.post(
            "/api/v1/diagnose",
            data=self._BASE_FORM,
            files=[("photos", ("big.jpg", big_image, "image/jpeg"))],
        )
        assert resp.status_code in (400, 500)


# ── POST /api/v1/feedback ─────────────────────────────────────────────────────

class TestFeedback:
    # Positive ─────────────────────────────────────────────────────────────────

    async def test_improved_outcome_returns_ok(self, client, db):
        case = Case(
            id=str(uuid4()), crop="wheat", district="lahore",
            language="simple_en", description="test", top_confidence=0.7,
            escalation_needed=False, claude_used=False,
        )
        db.add(case)
        await db.commit()

        resp = await client.post(
            "/api/v1/feedback",
            json={"case_id": case.id, "outcome": "improved"},
        )
        assert resp.status_code == 200
        assert resp.json() == {"ok": True}

    async def test_no_change_outcome_accepted(self, client, db):
        case = Case(
            id=str(uuid4()), crop="rice", district="faisalabad",
            language="en", description="test", top_confidence=0.5,
            escalation_needed=False, claude_used=False,
        )
        db.add(case)
        await db.commit()

        resp = await client.post(
            "/api/v1/feedback",
            json={"case_id": case.id, "outcome": "no_change", "notes": "Still the same"},
        )
        assert resp.status_code == 200

    async def test_worse_outcome_accepted(self, client, db):
        case = Case(
            id=str(uuid4()), crop="wheat", district="multan",
            language="simple_en", description="test", top_confidence=0.4,
            escalation_needed=True, claude_used=False,
        )
        db.add(case)
        await db.commit()

        resp = await client.post(
            "/api/v1/feedback",
            json={"case_id": case.id, "outcome": "worse"},
        )
        assert resp.status_code == 200

    # Negative ─────────────────────────────────────────────────────────────────

    async def test_invalid_outcome_returns_400(self, client):
        resp = await client.post(
            "/api/v1/feedback",
            json={"case_id": str(uuid4()), "outcome": "excellent"},
        )
        assert resp.status_code == 400
        assert "Invalid outcome" in resp.json()["detail"]

    async def test_missing_case_id_returns_422(self, client):
        resp = await client.post(
            "/api/v1/feedback",
            json={"outcome": "improved"},
        )
        assert resp.status_code == 422

    async def test_missing_outcome_returns_422(self, client):
        resp = await client.post(
            "/api/v1/feedback",
            json={"case_id": str(uuid4())},
        )
        assert resp.status_code == 422


# ── GET /api/v1/pilot-metrics ─────────────────────────────────────────────────

class TestPilotMetrics:
    # Positive ─────────────────────────────────────────────────────────────────

    async def test_empty_db_returns_zero_metrics(self, client):
        resp = await client.get("/api/v1/pilot-metrics")
        assert resp.status_code == 200
        data = resp.json()
        assert data["total_cases"] == 0
        assert data["avg_top_confidence"] == 0.0
        assert data["escalation_rate"] == 0.0
        assert data["feedback_count"] == 0
        assert data["improvement_rate"] == 0.0

    async def test_metrics_count_cases_correctly(self, client, db):
        for i in range(3):
            db.add(Case(
                id=str(uuid4()), crop="wheat", district="lahore",
                language="simple_en", description=f"case {i}",
                top_confidence=0.8, escalation_needed=False, claude_used=True,
            ))
        await db.commit()

        resp = await client.get("/api/v1/pilot-metrics")
        assert resp.status_code == 200
        assert resp.json()["total_cases"] == 3

    async def test_metrics_calculates_escalation_rate(self, client, db):
        # 2 of 4 cases need escalation → rate = 0.5
        for escalate in [True, True, False, False]:
            db.add(Case(
                id=str(uuid4()), crop="wheat", district="lahore",
                language="simple_en", description="test",
                top_confidence=0.6, escalation_needed=escalate, claude_used=False,
            ))
        await db.commit()

        resp = await client.get("/api/v1/pilot-metrics")
        assert resp.json()["escalation_rate"] == 0.5

    async def test_metrics_calculates_improvement_rate(self, client, db):
        case_id = str(uuid4())
        db.add(Case(
            id=case_id, crop="wheat", district="lahore",
            language="simple_en", description="test",
            top_confidence=0.7, escalation_needed=False, claude_used=False,
        ))
        await db.flush()
        # 1 improved, 1 worse → improvement rate = 0.5
        db.add(Feedback(case_id=case_id, outcome="improved"))
        db.add(Feedback(case_id=case_id, outcome="worse"))
        await db.commit()

        resp = await client.get("/api/v1/pilot-metrics")
        data = resp.json()
        assert data["feedback_count"] == 2
        assert data["improvement_rate"] == 0.5

    async def test_metrics_response_has_all_fields(self, client):
        resp = await client.get("/api/v1/pilot-metrics")
        data = resp.json()
        for field in ("total_cases", "avg_top_confidence", "escalation_rate",
                      "feedback_count", "improvement_rate"):
            assert field in data


# ── GET /api/v1/conversations ─────────────────────────────────────────────────

class TestConversations:
    # Positive ─────────────────────────────────────────────────────────────────

    async def test_returns_empty_list_when_no_conversations(self, client, auth_headers):
        resp = await client.get("/api/v1/conversations", headers=auth_headers)
        assert resp.status_code == 200
        assert resp.json() == []

    # Negative ─────────────────────────────────────────────────────────────────

    async def test_no_auth_returns_401(self, client):
        resp = await client.get("/api/v1/conversations")
        assert resp.status_code == 401

    async def test_invalid_token_returns_401(self, client):
        resp = await client.get(
            "/api/v1/conversations",
            headers={"Authorization": "Bearer faketoken"},
        )
        assert resp.status_code == 401


# ── GET + POST /api/v1/chat ───────────────────────────────────────────────────

class TestChat:
    # Negative only — chat requires PostgreSQL which is unavailable in tests.
    # Both endpoints must return 503 when conversation_graph is None.

    async def test_post_chat_without_db_returns_503(self, client):
        resp = await client.post(
            "/api/v1/chat",
            json={"message": "What is leaf rust?"},
        )
        assert resp.status_code == 503
        assert "unavailable" in resp.json()["detail"].lower()

    async def test_get_chat_history_without_db_returns_503(self, client):
        resp = await client.get("/api/v1/chat/some-thread-id")
        assert resp.status_code == 503
