# AI Crop Advisor

A production application for a farming cooperative:
- Accepts plain-language crop issue descriptions and photo uploads.
- Produces likely diagnosis, practical treatments, prevention guidance, and local supplier contacts.
- Adapts recommendations using district climate and soil context.
- Uses Claude multimodal inference with retrieval-augmented grounding.
- Supports authenticated users with persistent conversation history.

## Features

- Mobile-first web portal with login, signup, and OTP email verification.
- FastAPI backend with multimodal diagnosis orchestration:
  - Text symptom parsing and keyword extraction
  - Claude image + text reasoning (with deterministic fallback)
  - Vector retrieval from agronomy knowledge base (ChromaDB + Ollama embeddings)
  - Policy guardrails and escalation logic
- District-level weather and soil context.
- Supplier matching by district and treatment category.
- Follow-up conversation agent (LangGraph) seeded with the diagnosis result.
- Per-user conversation history (requires PostgreSQL).
- 7-14 day outcome feedback capture.
- Pilot metrics endpoint for monitoring adoption and quality.
- Image storage: local filesystem or S3/MinIO.

## Setup

1. Create virtual environment and install dependencies:
   ```bash
   uv venv
   uv pip install -r requirements.txt
   ```

2. Pull the embedding model (required for RAG):
   ```bash
   ollama pull nomic-embed-text
   ```

3. Configure environment variables in `.env`:
   ```bash
   cp .env.example .env   # if available, otherwise create .env
   ```

4. Start the API:
   ```bash
   uvicorn app.main:app --reload
   ```

5. Open [http://127.0.0.1:8000](http://127.0.0.1:8000)

## Environment Variables

| Variable | Default | Notes |
|---|---|---|
| `ANTHROPIC_API_KEY` | _(blank)_ | If blank, deterministic fallback is used |
| `DATABASE_URL` | `sqlite+aiosqlite:///./app/storage/app.db` | PostgreSQL required for chat (`postgresql+asyncpg://...`) |
| `JWT_SECRET` | `dev-secret-change-me` | Change in production |
| `SMTP_HOST` | _(blank)_ | When blank, OTP codes are printed to server logs |
| `SMTP_PORT` | `587` | |
| `SMTP_USER` | _(blank)_ | |
| `SMTP_PASSWORD` | _(blank)_ | |
| `SMTP_FROM` | `noreply@cropadvisor.ai` | |
| `STORAGE_BACKEND` | `local` | Set to `s3` for S3/MinIO |
| `LOCAL_STORAGE_PATH` | `./app/storage/images` | Used when `STORAGE_BACKEND=local` |
| `S3_BUCKET` | `crop-advisor-images` | Used when `STORAGE_BACKEND=s3` |
| `S3_ENDPOINT_URL` | _(blank)_ | For MinIO or custom S3-compatible endpoint |
| `S3_ACCESS_KEY` | _(blank)_ | |
| `S3_SECRET_KEY` | _(blank)_ | |
| `S3_REGION` | `us-east-1` | |

## API Reference

### Auth

| Method | Path | Description |
|---|---|---|
| `POST` | `/api/v1/auth/signup` | Register a new account; sends OTP to email |
| `POST` | `/api/v1/auth/verify-email` | Verify OTP and receive a JWT |
| `POST` | `/api/v1/auth/login` | Login with email + password; returns JWT |
| `GET` | `/api/v1/auth/me` | Get current user info (requires JWT) |
| `PUT` | `/api/v1/auth/me` | Update display name (requires JWT) |
| `PUT` | `/api/v1/auth/password` | Change password (requires JWT) |

### Diagnosis

| Method | Path | Description |
|---|---|---|
| `POST` | `/api/v1/diagnose` | Submit crop issue with text, district, crop, language, and optional photos |
| `POST` | `/api/v1/feedback` | Submit outcome feedback (`improved` / `no_change` / `worse`) |
| `GET` | `/api/v1/pilot-metrics` | Monitor pilot KPIs |

### Chat

| Method | Path | Description |
|---|---|---|
| `POST` | `/api/v1/chat` | Send a message in a conversation thread |
| `GET` | `/api/v1/chat/{thread_id}` | Retrieve conversation history |
| `GET` | `/api/v1/conversations` | List all conversations for the authenticated user |

### System

| Method | Path | Description |
|---|---|---|
| `GET` | `/api/v1/health` | Health check (DB ping) |
| `GET` | `/api/v1/db-info` | Database runtime info |

## Data Files

| File | Purpose |
|---|---|
| `app/data/mvp_scope.json` | Supported crops and languages |
| `app/data/agronomy_kb.json` | Agronomy knowledge base for RAG |
| `app/data/regions.json` | District climate and soil data |
| `app/data/suppliers.json` | Local supplier directory |

To add a new crop: update `mvp_scope.json` and `agronomy_kb.json`, then delete `app/storage/chroma/` to force ChromaDB repopulation.

## Architecture

**Diagnosis pipeline** (`POST /api/v1/diagnose`): keyword signal extraction → ChromaDB semantic search → rule-based deterministic fallback → Claude multimodal inference → supplier matching. Claude failure never breaks the endpoint.

**Conversation agent** (`app/services/conversation_agent.py`): LangGraph single-node graph with `AsyncPostgresSaver` checkpointing. Only created when `DATABASE_URL` is PostgreSQL; `/api/v1/chat` returns 503 on SQLite.

**Auth**: JWT-based. Two dependencies — `get_current_user` (optional) for public endpoints, `require_current_user` (raises 401) for protected ones. Email verification via 6-digit OTP (10-minute expiry).

**Storage**: Pluggable backend — local filesystem (default) or S3/MinIO controlled by `STORAGE_BACKEND`. Images validated by magic bytes (JPEG, PNG, WebP, GIF) and capped at 8 MB.

**Schema management**: `init_db()` runs `create_all` + `_add_missing_columns_sync` at startup. Alembic is installed but not wired to startup.

## Notes

- If `ANTHROPIC_API_KEY` is missing, the deterministic fallback still returns a valid diagnosis.
- Chat history requires PostgreSQL — SQLite does not support the conversation agent.
- OTP emails are printed to server logs when `SMTP_HOST` is not set (dev mode).
- Designed for smallholder affordability with non-chemical first recommendations.
