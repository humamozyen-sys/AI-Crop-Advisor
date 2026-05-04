"""
DiagnosisService — fully async.

Flow:
  1. Extract symptom signals from text + filename heuristics (fast, deterministic)
  2. Query ChromaDB for semantically similar KB entries (Ollama embeddings)
  3. Score and rank candidates with rule-based logic → deterministic fallback result
  4. Call Claude (AsyncAnthropic) for multimodal reasoning; on any failure keep fallback
  5. Match local suppliers by district + treatment category
  6. Build escalation decision and follow-up questions
"""

import logging
from typing import Any

from app.models import DiagnosisItem, Escalation, Supplier, TreatmentOption
from app.services.claude_client import ClaudeCropAdvisorClient
from app.services.data_store import load_regions, load_scope, load_suppliers
from app.services.rag import ChromaRAGRetriever

logger = logging.getLogger(__name__)

_KEYWORD_SYMPTOMS: dict[str, str] = {
    "spots": "leaf spots",
    "lesion": "diamond lesions",
    "yellow": "yellow lower leaves",
    "rot": "fruit rot",
    "hole": "holes in bolls",
    "worm": "larvae visible",
    "larvae": "larvae visible",
    "stunt": "stunted growth",
    "curl": "distorted and curled leaves",
    "wilt": "wilting",
    "mold": "sooty mold",
    "mould": "sooty mold",
    "rust": "orange-brown pustules on leaves",
    "powder": "white powdery coating on leaves",
    "blotch": "dark brown spots",
    "hopperburn": "hopperburn",
    "lodg": "lodging of plants",
    "droop": "wilting",
    "pale": "pale plants",
}


class DiagnosisService:
    def __init__(self, retriever: ChromaRAGRetriever) -> None:
        self._retriever = retriever
        self._regions = load_regions()
        self._suppliers = load_suppliers()
        self._scope = load_scope()
        self._claude = ClaudeCropAdvisorClient()

    # ── Helpers ───────────────────────────────────────────────────────────────

    def _extract_signals(self, text: str, file_names: list[str]) -> list[str]:
        lower = text.lower()
        signals: list[str] = []
        for token, mapped in _KEYWORD_SYMPTOMS.items():
            if token in lower and mapped not in signals:
                signals.append(mapped)
        for name in file_names:
            name_lower = name.lower()
            for token, mapped in _KEYWORD_SYMPTOMS.items():
                if token in name_lower and mapped not in signals:
                    signals.append(mapped)
        return signals

    def _score_entry(
        self,
        entry: dict[str, Any],
        crop: str,
        climate_zone: str,
        signals: list[str],
    ) -> float:
        score = 0.2
        if entry["crop"] == crop:
            score += 0.35
        matches = len(set(signals) & set(entry.get("symptoms", [])))
        score += min(matches * 0.12, 0.30)
        if climate_zone in entry.get("risk_climate", []):
            score += 0.15
        return min(round(score, 2), 0.98)

    def _confidence_label(self, value: float) -> str:
        t = self._scope["confidence_thresholds"]
        if value >= t["high"]:
            return "High"
        if value >= t["medium"]:
            return "Medium"
        return "Low"

    def _build_fallback(
        self,
        rag_entries: list[dict[str, Any]],
        crop: str,
        climate_zone: str,
        signals: list[str],
    ) -> tuple[list[DiagnosisItem], list[TreatmentOption], list[str], list[str], float]:
        scored = [
            (e, self._score_entry(e, crop, climate_zone, signals))
            for e in rag_entries
            if self._score_entry(e, crop, climate_zone, signals) >= 0.35
        ]
        scored.sort(key=lambda x: x[1], reverse=True)
        top = scored[:3]

        diagnoses = [
            DiagnosisItem(
                condition=e["condition"],
                confidence=s,
                confidence_label=self._confidence_label(s),
                why=[
                    f"Symptom matches: {len(set(signals) & set(e.get('symptoms', [])))}",
                    f"Climate match: {'yes' if climate_zone in e.get('risk_climate', []) else 'no'}",
                ],
            )
            for e, s in top
        ]

        treatment_map: dict[tuple, dict] = {}
        prevention: list[str] = []
        safety: list[str] = []
        for e, _ in top:
            for t in e.get("treatments", []):
                key = (t["type"], t["category"], t["action"])
                treatment_map[key] = t
            prevention.extend(e.get("prevention", []))
            safety.extend(e.get("safety_notes", []))

        treatments = [
            TreatmentOption(tier=v["type"], category=v["category"], action=v["action"])
            for v in treatment_map.values()
        ]
        treatments.sort(key=lambda t: (t.tier != "low_cost", t.category))

        top_conf = top[0][1] if top else 0.0
        return (
            diagnoses,
            treatments,
            list(dict.fromkeys(prevention))[:5],
            list(dict.fromkeys(safety))[:5],
            round(top_conf, 2),
        )

    def _build_escalation(self, top_confidence: float, signals_count: int) -> Escalation:
        min_conf = self._scope["escalation_rules"]["min_confidence_for_autonomous_advice"]
        if top_confidence < min_conf:
            return Escalation(needed=True, reason="Low confidence — please consult a field expert.")
        if signals_count < 1:
            return Escalation(
                needed=True,
                reason="Insufficient symptom detail — provide more information or consult an expert.",
            )
        return Escalation(needed=False)

    def _next_questions(self, signals_count: int, top_confidence: float) -> list[str]:
        questions: list[str] = []
        if signals_count < 2:
            questions.append("Do you see spots, holes, or yellowing? Describe the shape and colour.")
            questions.append("Is the problem on old leaves, new leaves, or the fruit?")
        if top_confidence < 0.65:
            questions.append("How many days since symptoms first appeared, and is it spreading quickly?")
        return questions

    def _retrieve_context(self, crop: str, climate_zone: str, description: str) -> tuple[list[dict[str, Any]], bool]:
        """Retrieve RAG context; retry with a crop-agnostic query when needed."""
        rag_entries = self._retriever.query(
            crop=crop,
            climate_zone=climate_zone,
            description=description,
        )
        used_crop_agnostic_retry = False

        # For unknown/new crops, broaden retrieval so Claude still gets useful context.
        if not rag_entries:
            used_crop_agnostic_retry = True
            retry_description = f"{description}. Farmer-reported crop: {crop}"
            rag_entries = self._retriever.query(
                crop="",
                climate_zone=climate_zone,
                description=retry_description,
                top_k=8,
            )

        return rag_entries, used_crop_agnostic_retry

    # ── Main async entry point ────────────────────────────────────────────────

    async def diagnose(
        self,
        crop: str,
        district: str,
        description: str,
        images: list[dict[str, Any]],
    ) -> tuple[
        list[DiagnosisItem],
        list[TreatmentOption],
        list[str],
        list[str],
        list[Supplier],
        Escalation,
        list[str],
        dict[str, Any],
    ]:
        region = self._regions.get(district)
        if not region:
            raise ValueError(f"Unsupported district: {district}")

        climate_zone: str = region["climate_zone"]
        soil_summary = (
            f"pH {region['soil']['ph']}, "
            f"{region['soil']['texture']}, "
            f"organic matter {region['soil']['organic_matter_pct']}%"
        )

        file_names = [i["file_name"] for i in images]
        signals = self._extract_signals(description, file_names)

        # Semantic retrieval via ChromaDB + Ollama
        rag_entries, used_crop_agnostic_retry = self._retrieve_context(
            crop=crop,
            climate_zone=climate_zone,
            description=description,
        )
        logger.debug("RAG returned %d entries for crop=%s", len(rag_entries), crop)

        # Build deterministic baseline (always succeeds)
        diagnoses, treatments, prevention, safety, top_confidence = self._build_fallback(
            rag_entries, crop, climate_zone, signals
        )
        questions = self._next_questions(len(signals), top_confidence)
        claude_used = False

        # True only when at least one retrieved entry is actually for this crop
        kb_has_crop = any(e.get("crop", "").lower() == crop.lower() for e in rag_entries)

        # Attempt Claude multimodal inference; on failure keep fallback
        try:
            model_output = await self._claude.infer_case(
                crop=crop,
                district=district,
                climate_zone=climate_zone,
                soil_summary=soil_summary,
                description=description,
                retrieved_context=rag_entries,
                images=images,
                kb_has_crop=kb_has_crop,
            )
            claude_used = True

            parsed_diagnoses: list[DiagnosisItem] = []
            for row in model_output.get("diagnoses", [])[:3]:
                conf = float(row.get("confidence", 0))
                conf = max(0.0, min(conf, 0.99))
                parsed_diagnoses.append(
                    DiagnosisItem(
                        condition=str(row.get("condition", "unknown")),
                        confidence=round(conf, 2),
                        confidence_label=self._confidence_label(conf),
                        why=[str(x) for x in row.get("why", [])][:3],
                    )
                )
            if parsed_diagnoses:
                diagnoses = parsed_diagnoses
                top_confidence = diagnoses[0].confidence

            parsed_treatments: list[TreatmentOption] = []
            for row in model_output.get("treatments", []):
                tier = str(row.get("tier", "medium_cost"))
                if tier not in {"low_cost", "medium_cost"}:
                    tier = "medium_cost"
                parsed_treatments.append(
                    TreatmentOption(
                        tier=tier,
                        category=str(row.get("category", "general")),
                        action=str(row.get("action", "")),
                    )
                )
            if parsed_treatments:
                treatments = parsed_treatments[:6]

            prevention = [str(x) for x in model_output.get("prevention", [])][:5] or prevention
            safety = [str(x) for x in model_output.get("safety_notes", [])][:5] or safety
            questions = [str(x) for x in model_output.get("next_questions", [])][:3] or questions

        except Exception as exc:
            logger.warning(
                "Claude inference failed (%s: %s) — using deterministic fallback.",
                type(exc).__name__,
                exc,
            )

        # Supplier matching
        # Map KB/Claude treatment categories to supplier catalogue categories
        _CATEGORY_MAP: dict[str, set[str]] = {
            "bio_control":    {"pesticide", "insecticide", "chemical"},
            "bactericide":    {"pesticide", "insecticide", "chemical", "fungicide"},
            "soil_conditioner": {"fertilizer", "chemical"},
            "fungicide":      {"fungicide", "chemical"},
            "insecticide":    {"insecticide", "pesticide"},
            "fertilizer":     {"fertilizer"},
        }
        supplier_categories: set[str] = set()
        for cat in {t.category for t in treatments}:
            supplier_categories |= _CATEGORY_MAP.get(cat, {cat})

        district_lower = district.strip().lower()
        matched_suppliers = [
            Supplier(
                name=s["name"],
                phone=s["phone"],
                address=s["address"],
                district=s["district"],
            )
            for s in self._suppliers
            if s.get("district", "").strip().lower() == district_lower
            and supplier_categories & set(s.get("categories", []))
        ][:5]

        escalation = self._build_escalation(top_confidence, len(signals))
        if escalation.needed and "Call cooperative agronomist" not in safety:
            safety.append("Call cooperative agronomist if spread increases in 24–48 hours.")

        meta: dict[str, Any] = {
            "climate_zone": climate_zone,
            "soil_summary": soil_summary,
            "signals": signals,
            "top_confidence": round(top_confidence, 2),
            "rag_documents_used": len(rag_entries),
            "rag_crop_agnostic_retry": used_crop_agnostic_retry,
            "kb_has_crop": kb_has_crop,
            "claude_used": claude_used,
        }

        return (
            diagnoses,
            treatments,
            prevention,
            safety,
            matched_suppliers,
            escalation,
            questions,
            meta,
        )
