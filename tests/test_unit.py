"""
Unit tests for service-layer logic and storage utilities.

These tests avoid HTTP and the full app stack — they call classes and functions
directly so failures are isolated to the unit under test.
"""

import pytest
import pytest_asyncio
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import MagicMock, patch

from fastapi import HTTPException

from app.services.auth import (
    create_access_token,
    decode_access_token,
    hash_password,
    verify_password,
)
from app.services.diagnosis import DiagnosisService
from app.services.storage import validate_image, LocalStorageBackend

from tests.conftest import MOCK_KB_ENTRY


# ── Auth service — password hashing ──────────────────────────────────────────

class TestPasswordHashing:
    def test_hash_is_not_plaintext(self):
        assert hash_password("Password1") != "Password1"

    def test_correct_password_verifies(self):
        hashed = hash_password("MySecurePass1")
        assert verify_password("MySecurePass1", hashed) is True

    def test_wrong_password_does_not_verify(self):
        hashed = hash_password("MySecurePass1")
        assert verify_password("WrongPassword1", hashed) is False

    def test_different_hashes_for_same_password(self):
        # PBKDF2 uses random salts — same input → different hashes
        h1 = hash_password("Password1")
        h2 = hash_password("Password1")
        assert h1 != h2

    def test_empty_password_is_hashable(self):
        # No crash — the value doesn't matter for format
        hashed = hash_password("")
        assert isinstance(hashed, str)


# ── Auth service — JWT tokens ─────────────────────────────────────────────────

class TestJWTTokens:
    def test_encode_decode_round_trip(self):
        user_id = "user-abc-123"
        token = create_access_token(user_id)
        assert decode_access_token(token) == user_id

    def test_token_is_a_non_empty_string(self):
        token = create_access_token("user-1")
        assert isinstance(token, str)
        assert len(token) > 10

    def test_expired_token_raises_401(self):
        import jwt
        from app.services.auth import JWT_SECRET, JWT_ALGORITHM

        expired_payload = {
            "sub": "user-1",
            "exp": datetime.now(timezone.utc) - timedelta(seconds=1),
        }
        expired_token = jwt.encode(expired_payload, JWT_SECRET, algorithm=JWT_ALGORITHM)

        with pytest.raises(HTTPException) as exc_info:
            decode_access_token(expired_token)
        assert exc_info.value.status_code == 401
        assert "expired" in exc_info.value.detail.lower()

    def test_tampered_token_raises_401(self):
        token = create_access_token("user-1")
        bad_token = token[:-5] + "XXXXX"
        with pytest.raises(HTTPException) as exc_info:
            decode_access_token(bad_token)
        assert exc_info.value.status_code == 401

    def test_random_string_raises_401(self):
        with pytest.raises(HTTPException) as exc_info:
            decode_access_token("not.a.real.token")
        assert exc_info.value.status_code == 401

    def test_token_missing_sub_raises_401(self):
        import jwt
        from app.services.auth import JWT_SECRET, JWT_ALGORITHM

        payload = {"exp": datetime.now(timezone.utc) + timedelta(days=1)}
        token = jwt.encode(payload, JWT_SECRET, algorithm=JWT_ALGORITHM)

        with pytest.raises(HTTPException) as exc_info:
            decode_access_token(token)
        assert exc_info.value.status_code == 401


# ── DiagnosisService — signal extraction ─────────────────────────────────────

@pytest.fixture
def diagnosis_service():
    """DiagnosisService with a mocked retriever — no ChromaDB/Ollama needed."""
    mock_retriever = MagicMock()
    mock_retriever.query.return_value = [MOCK_KB_ENTRY]
    return DiagnosisService(retriever=mock_retriever)


class TestSignalExtraction:
    def test_rust_keyword_maps_to_pustules(self, diagnosis_service):
        signals = diagnosis_service._extract_signals("plants show rust everywhere", [])
        assert "orange-brown pustules on leaves" in signals

    def test_yellow_keyword_maps_to_yellow_lower_leaves(self, diagnosis_service):
        signals = diagnosis_service._extract_signals("leaves are turning yellow", [])
        assert "yellow lower leaves" in signals

    def test_wilt_keyword_maps_to_wilting(self, diagnosis_service):
        signals = diagnosis_service._extract_signals("crop is wilting badly", [])
        assert "wilting" in signals

    def test_multiple_keywords_in_one_sentence(self, diagnosis_service):
        signals = diagnosis_service._extract_signals("yellow leaves with rust spots", [])
        assert "yellow lower leaves" in signals
        assert "orange-brown pustules on leaves" in signals

    def test_empty_text_returns_empty_signals(self, diagnosis_service):
        signals = diagnosis_service._extract_signals("", [])
        assert signals == []

    def test_keyword_in_filename_is_extracted(self, diagnosis_service):
        signals = diagnosis_service._extract_signals("", ["rust_damage_photo.jpg"])
        assert "orange-brown pustules on leaves" in signals

    def test_no_match_returns_empty(self, diagnosis_service):
        signals = diagnosis_service._extract_signals("the sky is blue", [])
        assert signals == []

    def test_duplicate_signals_not_added_twice(self, diagnosis_service):
        signals = diagnosis_service._extract_signals("rust and more rust symptoms", [])
        assert signals.count("orange-brown pustules on leaves") == 1


# ── DiagnosisService — entry scoring ─────────────────────────────────────────

class TestEntryScoring:
    def test_base_score_is_0_2(self, diagnosis_service):
        entry = {"crop": "tomato", "symptoms": [], "risk_climate": []}
        score = diagnosis_service._score_entry(entry, "wheat", "arid", [])
        assert score == 0.2  # no matches

    def test_crop_match_adds_0_35(self, diagnosis_service):
        entry = {"crop": "wheat", "symptoms": [], "risk_climate": []}
        score = diagnosis_service._score_entry(entry, "wheat", "arid", [])
        assert score == pytest.approx(0.55)

    def test_climate_match_adds_0_15(self, diagnosis_service):
        entry = {"crop": "tomato", "symptoms": [], "risk_climate": ["arid"]}
        score = diagnosis_service._score_entry(entry, "wheat", "arid", [])
        assert score == pytest.approx(0.35)

    def test_symptom_match_adds_0_12_each(self, diagnosis_service):
        symptom = "yellow lower leaves"
        entry = {"crop": "tomato", "symptoms": [symptom], "risk_climate": []}
        score = diagnosis_service._score_entry(entry, "wheat", "arid", [symptom])
        assert score == pytest.approx(0.32)

    def test_max_symptom_contribution_is_capped_at_0_30(self, diagnosis_service):
        symptoms = [f"symptom_{i}" for i in range(10)]
        entry = {"crop": "tomato", "symptoms": symptoms, "risk_climate": []}
        score = diagnosis_service._score_entry(entry, "wheat", "arid", symptoms)
        assert score == pytest.approx(0.50)  # 0.2 base + 0.30 capped

    def test_full_match_score_bounded_at_0_98(self, diagnosis_service):
        symptoms = [f"s{i}" for i in range(10)]
        entry = {"crop": "wheat", "symptoms": symptoms, "risk_climate": ["arid"]}
        score = diagnosis_service._score_entry(entry, "wheat", "arid", symptoms)
        assert score <= 0.98


# ── DiagnosisService — confidence labels ─────────────────────────────────────

class TestConfidenceLabel:
    def test_high_label_at_0_75(self, diagnosis_service):
        assert diagnosis_service._confidence_label(0.75) == "High"

    def test_high_label_above_threshold(self, diagnosis_service):
        assert diagnosis_service._confidence_label(0.90) == "High"

    def test_medium_label_at_0_5(self, diagnosis_service):
        assert diagnosis_service._confidence_label(0.50) == "Medium"

    def test_medium_label_below_high_threshold(self, diagnosis_service):
        assert diagnosis_service._confidence_label(0.74) == "Medium"

    def test_low_label_below_medium_threshold(self, diagnosis_service):
        assert diagnosis_service._confidence_label(0.49) == "Low"

    def test_low_label_at_zero(self, diagnosis_service):
        assert diagnosis_service._confidence_label(0.0) == "Low"


# ── DiagnosisService — escalation logic ──────────────────────────────────────

class TestEscalationLogic:
    def test_low_confidence_triggers_escalation(self, diagnosis_service):
        escalation = diagnosis_service._build_escalation(0.40, 3)
        assert escalation.needed is True
        assert escalation.reason is not None

    def test_confidence_at_threshold_no_escalation(self, diagnosis_service):
        # min_confidence_for_autonomous_advice = 0.55
        escalation = diagnosis_service._build_escalation(0.55, 2)
        assert escalation.needed is False

    def test_high_confidence_no_escalation(self, diagnosis_service):
        escalation = diagnosis_service._build_escalation(0.85, 3)
        assert escalation.needed is False

    def test_zero_signals_triggers_escalation(self, diagnosis_service):
        escalation = diagnosis_service._build_escalation(0.80, 0)
        assert escalation.needed is True

    def test_exactly_one_signal_no_escalation_when_confident(self, diagnosis_service):
        escalation = diagnosis_service._build_escalation(0.70, 1)
        assert escalation.needed is False


# ── DiagnosisService — follow-up questions ───────────────────────────────────

class TestNextQuestions:
    def test_few_signals_prompts_for_more_detail(self, diagnosis_service):
        questions = diagnosis_service._next_questions(signals_count=1, top_confidence=0.80)
        assert len(questions) >= 1

    def test_no_signals_prompts_for_description(self, diagnosis_service):
        questions = diagnosis_service._next_questions(signals_count=0, top_confidence=0.80)
        joined = " ".join(questions).lower()
        assert "spot" in joined or "yellow" in joined or "describe" in joined

    def test_low_confidence_adds_spread_question(self, diagnosis_service):
        questions = diagnosis_service._next_questions(signals_count=3, top_confidence=0.60)
        assert any("spread" in q.lower() or "days" in q.lower() for q in questions)

    def test_high_confidence_many_signals_returns_empty(self, diagnosis_service):
        questions = diagnosis_service._next_questions(signals_count=3, top_confidence=0.80)
        assert questions == []


# ── Storage — image validation ────────────────────────────────────────────────

class TestValidateImage:
    # Positive ─────────────────────────────────────────────────────────────────

    def test_valid_jpeg_passes(self):
        content = b"\xff\xd8\xff\xe0" + b"\x00" * 20
        validate_image(content, "photo.jpg")  # must not raise

    def test_valid_png_passes(self):
        content = b"\x89PNG" + b"\x00" * 20
        validate_image(content, "photo.png")

    def test_valid_gif_passes(self):
        content = b"GIF8" + b"\x00" * 20
        validate_image(content, "photo.gif")

    def test_valid_webp_passes(self):
        content = b"RIFF\x00\x00\x00\x00WEBP" + b"\x00" * 20
        validate_image(content, "photo.webp")

    # Negative ─────────────────────────────────────────────────────────────────

    def test_exceeds_8mb_raises_value_error(self):
        big = b"\xff\xd8\xff" + b"A" * (8 * 1024 * 1024 + 1)
        with pytest.raises(ValueError, match="8 MB"):
            validate_image(big, "big.jpg")

    def test_pdf_header_raises_value_error(self):
        with pytest.raises(ValueError, match="[Uu]nrecognised"):
            validate_image(b"%PDF-1.4 fake", "file.pdf")

    def test_plain_text_raises_value_error(self):
        with pytest.raises(ValueError):
            validate_image(b"just some text data", "file.jpg")

    def test_empty_bytes_raises_value_error(self):
        with pytest.raises((ValueError, IndexError)):
            validate_image(b"", "empty.jpg")


# ── Storage — LocalStorageBackend ─────────────────────────────────────────────

class TestLocalStorageBackend:
    @pytest_asyncio.fixture
    async def storage(self, tmp_path):
        return LocalStorageBackend(str(tmp_path))

    async def test_save_writes_file_to_disk(self, storage, tmp_path):
        content = b"\xff\xd8\xff\xe0" + b"\x00" * 20
        key, ct = await storage.save(content, "photo.jpg")
        assert (tmp_path / key).exists()
        assert ct == "image/jpeg"

    async def test_save_returns_unique_keys(self, storage):
        content = b"\xff\xd8\xff\xe0" + b"\x00" * 20
        key1, _ = await storage.save(content, "a.jpg")
        key2, _ = await storage.save(content, "a.jpg")
        assert key1 != key2

    async def test_public_url_starts_with_images_prefix(self, storage):
        url = await storage.public_url("abc123.jpg")
        assert url == "/images/abc123.jpg"

    async def test_save_png_returns_correct_content_type(self, storage):
        content = b"\x89PNG" + b"\x00" * 20
        _, ct = await storage.save(content, "image.png")
        assert ct == "image/png"

    async def test_creates_base_directory_if_missing(self, tmp_path):
        new_dir = str(tmp_path / "nested" / "storage")
        backend = LocalStorageBackend(new_dir)
        assert Path(new_dir).exists()
