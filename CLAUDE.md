# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Commands

```bash
pip install -r requirements.txt
ollama pull nomic-embed-text   # required for RAG embeddings
uvicorn app.main:app --reload  # must run from project root
```

## Key environment variables (`.env`)

| Variable | Default | Notes |
|---|---|---|
| `ANTHROPIC_API_KEY` | _(blank)_ | If blank, Claude is skipped and deterministic fallback is used |
| `DATABASE_URL` | `sqlite+aiosqlite:///./app/storage/app.db` | PostgreSQL required for chat (`postgresql+asyncpg://...`) |
| `SMTP_HOST` | _(blank)_ | When blank, OTP codes are printed to server logs |
| `STORAGE_BACKEND` | `local` | Set to `s3` for S3/MinIO |
| `JWT_SECRET` | `dev-secret-change-me` | |

## Architecture

**Diagnosis pipeline** (`POST /api/v1/diagnose`): keyword signal extraction → ChromaDB semantic search against `agronomy_kb.json` (via Ollama embeddings) → rule-based deterministic fallback → Claude multimodal inference → supplier matching. Claude failure never breaks the endpoint — the fallback result is always kept.

**Conversation agent** (`app/services/conversation_agent.py`): LangGraph single-node graph with `AsyncPostgresSaver` checkpointing. Only created when `DATABASE_URL` is PostgreSQL; `/api/v1/chat` returns 503 on SQLite.

**Schema management**: `init_db()` runs `create_all` + `_add_missing_columns_sync` at startup. Alembic is installed but not wired to startup. Add new columns to the ORM model and to `_add_missing_columns_sync` in `app/db.py`.

**Auth**: Two dependencies — `get_current_user` (optional, returns `None`) for public endpoints, `require_current_user` (raises 401) for protected ones.

**Static data** (`app/data/`): JSON files loaded once at startup. To add a new crop: update `mvp_scope.json` and `agronomy_kb.json`, then delete `app/storage/chroma/` to force ChromaDB repopulation.

## Conventions

- `app/models.py` — Pydantic models only; `app/orm_models.py` — SQLAlchemy models only
- DB write helpers use `db.flush()` (not `commit`); commit happens in the `get_db` dependency after the handler returns
- Data store functions use keyword-only args (`*` separator)

## Code Requirements
- Keep code simple and clean. Donot complicate things
- Use proper commenting wherever is needed. Avoid writing long comments. Keep it simple.
- Use modular approach wherever required, do not duplicated code. Use common functions instead.
- Think before doing anything.
- Always verify results after implementing any feature, bug etc.
- Use uv instead of regular python command