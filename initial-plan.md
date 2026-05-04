---
name: AI Crop Advisor Build
overview: Design a production-ready web portal that lets farmers submit text and photos of crop issues and receive localized diagnosis, treatment, prevention advice, and nearby supplier recommendations.
todos:
  - id: define-mvp-scope
    content: "Finalize MVP scope: crops, regions, languages, and confidence/escalation thresholds."
    status: completed
  - id: assemble-data-foundation
    content: Set up agronomy KB, weather/soil integration, and district supplier database schema.
    status: completed
  - id: build-multimodal-orchestrator
    content: Implement text+image diagnosis pipeline with retrieval-grounded recommendation generation.
    status: completed
  - id: deliver-farmer-portal
    content: Create mobile-first web portal with simple-language prompts, photo upload, and result cards.
    status: completed
  - id: add-safety-and-feedback-loops
    content: Implement guardrails, expert escalation path, and 7-14 day outcome feedback capture.
    status: completed
  - id: launch-and-measure
    content: Pilot in priority districts, track metrics, and iterate model/policy quality.
    status: completed
isProject: false
---

# AI-Powered Crop Advisory Solution Plan

## Goal

Build a web-based AI assistant for 2,000+ small farmers that accepts plain-language problem descriptions and photos, then returns:

- likely diagnosis(es)
- affordable treatment options
- preventive measures
- local supplier contacts for recommended inputs

The system should be understandable for non-technical farmers and account for district-level climate and soil conditions across multiple regions.

## Solution Blueprint

### 1) User Experience (Farmer Journey)

- **Input**: Farmer opens web portal, selects language, enters crop/problem description in simple words, optionally uploads 1-3 photos.
- **AI analysis**: System combines text + image + regional context (location, recent weather, soil profile, crop stage).
- **Output card** (simple language):
  - top 1-3 likely causes with confidence labels (High/Medium/Low)
  - practical treatment options split by **low-cost / medium-cost**
  - prevention tips for next cycle
  - “When to call expert” safety escalation flags
  - supplier list with distance/contact/stock hints
- **Follow-up chat**: AI asks clarifying questions when confidence is low (e.g., “Are leaf spots circular or irregular?”).

### 2) Core AI Architecture

- **Multimodal diagnosis pipeline**:
  1. Image quality check (blurry/dark detection)
  2. Crop + symptom extraction from text
  3. Vision model inference for disease/pest/nutrient deficiency candidates
  4. Retrieval from agronomy knowledge base constrained by crop + region + season
  5. LLM reasoning layer generates farmer-friendly recommendation and rationale
- **Recommendation policy layer**:
  - prioritize smallholder-feasible remedies (locally available, low-cost, safe)
  - include non-chemical first options where possible (IPM practices)
  - show chemical options only with dosage/safety waiting-period notes
- **Localization layer**:
  - district mapping to climate zone, recent rainfall/temp/humidity
  - soil profile joins (pH/texture/organic matter where available)
  - adapt treatment timing/dosage notes to local conditions

### 3) Data and Knowledge Sources

- **Knowledge Base**:
  - crop disease/pest/deficiency factsheets
  - treatment efficacy by crop stage
  - preventive agronomic practices
  - safety/regulatory constraints
- **Local context data**:
  - district-level weather feed (historical + current)
  - soil atlas / extension datasets
  - cropping calendar by region
- **Supplier data**:
  - vetted agro-input shops by district
  - product categories, phone/address, optional stock cadence
- **Feedback labels**:
  - user-reported outcome after 7-14 days (“improved / no change / worse”)
  - optional expert-validated samples for model tuning

### 4) System Components (Web Portal + Backend)

- **Frontend (web portal)**:
  - mobile-first lightweight UI, low-bandwidth optimized
  - language toggle and icon-led prompts
  - guided symptom form + photo upload
- **Backend services**:
  - API gateway
  - auth/session (co-op member ID or phone OTP)
  - diagnosis orchestrator (multimodal + RAG)
  - recommendation composer (cost-tiered options)
  - supplier matching service (geo lookup)
  - telemetry + feedback service
- **Storage**:
  - user submissions, image metadata, inference outputs
  - vector DB for agronomy documents
  - relational DB for suppliers, regions, outcomes

```mermaid
flowchart LR
  farmer[FarmerWebPortal] --> submit[SubmitTextAndPhotos]
  submit --> preproc[PreprocessAndQualityCheck]
  preproc --> vision[VisionDiagnosisModel]
  preproc --> nlp[TextSymptomParser]
  vision --> orchestrator[DiagnosisOrchestrator]
  nlp --> orchestrator
  orchestrator --> rag[RegionalAgronomyRAG]
  weather[WeatherSoilService] --> rag
  rag --> recommender[RecommendationPolicyLayer]
  supplierDb[LocalSupplierDB] --> supplierMatch[SupplierMatcher]
  recommender --> response[FarmerFriendlyAdvice]
  supplierMatch --> response
  response --> farmer
  farmer --> feedback[OutcomeFeedback]
  feedback --> modelOps[EvaluationAndModelTuning]
```



## Delivery Plan (Phased)

### Phase 1: MVP (8-10 weeks)

- Text + photo intake via web portal
- Top 20 crops and top regional disease/pest issues
- District-level localization rules
- Supplier recommendations by district
- Human escalation workflow for low-confidence cases

### Phase 2: Reliability + Scale (6-8 weeks)

- Expand crops/conditions coverage
- Better confidence calibration and clarifying-question logic
- Add treatment availability ranking (price/stock proximity)
- Add multilingual support and voice-assisted input (optional)

### Phase 3: Optimization (ongoing)

- Continuous evaluation with outcome feedback loop
- Active learning from expert-reviewed difficult cases
- Seasonal recommendation tuning and A/B testing of advice style

## Safety, Quality, and Trust

- **Medical-like caution model**: never present uncertain diagnosis as certainty.
- **Guardrails**:
  - prohibit unsafe pesticide advice
  - dosage and pre-harvest interval warnings
  - child/pet/environment safety reminders
- **Escalation triggers**:
  - low model confidence
  - signs of severe spread/toxicity
  - repeated no-improvement outcomes
- **Transparency**: show “why this diagnosis” in simple bullets.

## Success Metrics

- Diagnostic top-3 accuracy (expert-validated sample)
- Farmer comprehension score (can user explain next action?)
- Treatment adoption rate
- Improvement rate after 7-14 days
- Time-to-advice and repeat usage rate
- Escalation precision (how often escalation was necessary)

## Implementation Defaults (for immediate start)

- Mobile-first web app as primary channel
- Multimodal model + RAG architecture
- District-level localization as baseline granularity
- Recommendation output capped at 3 actionable options per case
- Cost-tiered advice tuned for smallholder affordability

## Risks and Mitigations

- **Poor image quality** -> guided photo tips + retake prompts.
- **Sparse local supplier data** -> start with verified co-op partner list, expand weekly.
- **Model hallucination risk** -> strict retrieval grounding + policy constraints.
- **Regional variability** -> begin with highest-volume districts, then scale.

