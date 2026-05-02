# AI Crop Advisor MVP

A production-style MVP for a farming cooperative:
- Accepts plain-language crop issue descriptions and photo uploads.
- Produces likely diagnosis, practical treatments, prevention guidance, and local supplier contacts.
- Adapts recommendations using district climate and soil context.
- Uses Claude multimodal inference with retrieval-augmented grounding.

## Features

- Mobile-first web portal.
- FastAPI backend with multimodal diagnosis orchestration:
  - text symptom parsing
  - Claude image + text reasoning
  - vector retrieval from agronomy knowledge base (RAG)
  - policy guardrails and escalation logic
- District-level weather and soil context.
- Supplier matching by district and treatment category.
- 7-14 day outcome feedback capture.
- Pilot metrics endpoint for monitoring adoption and quality.

## Run

1. Create virtual environment and install dependencies:
   - `python -m venv .venv`
   - `.venv\\Scripts\\activate`
   - `pip install -r requirements.txt`
2. Set API key in project file:
   - open `.env`
   - set `ANTHROPIC_API_KEY=your_real_key`
   - (optional) copy `.env.example` to `.env` first
3. Start API:
   - `uvicorn app.main:app --reload`
4. Open:
   - [http://127.0.0.1:8000](http://127.0.0.1:8000)

## API highlights

- `POST /api/v1/diagnose` - submit case with text, district, crop, language, photos
- `POST /api/v1/feedback` - store outcome feedback after treatment
- `GET /api/v1/pilot-metrics` - monitor pilot KPIs

## Data files

- `app/data/mvp_scope.json`
- `app/data/agronomy_kb.json`
- `app/data/regions.json`
- `app/data/suppliers.json`

## Notes

- If `ANTHROPIC_API_KEY` is missing/unavailable, deterministic fallback still works.
- Designed for smallholder affordability with non-chemical first recommendations.
