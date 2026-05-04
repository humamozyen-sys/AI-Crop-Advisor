import os
from contextlib import asynccontextmanager
from typing import Annotated, List
from uuid import uuid4

from fastapi import Depends, FastAPI, File, Form, UploadFile
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from fastapi import Request, HTTPException

from langchain_core.messages import AIMessage

from app.models import (
    ChatMessage,
    ChatRequest,
    ChatResponse,
    ConversationSummary,
    DiagnosisResponse,
    FeedbackRequest,
    PilotMetrics,
)
from app.db import db_runtime_info, get_db, init_db
from app.orm_models import User
from app.routers.auth import router as auth_router
from app.services.auth import get_current_user
from app.services.conversation_agent import chat, create_conversation_graph, get_history
from app.services.data_store import (
    append_feedback,
    create_case,
    create_image_record,
    create_user_conversation,
    get_user_conversations,
    load_regions,
    load_scope,
)
from app.services.diagnosis import DiagnosisService
from app.services.metrics import build_pilot_metrics
from app.services.rag import ChromaRAGRetriever
from app.services.storage import get_storage_backend, validate_image


@asynccontextmanager
async def lifespan(app: FastAPI):
    await init_db()
    app.state.diagnosis_service = DiagnosisService(retriever=ChromaRAGRetriever())
    app.state.scope = load_scope()
    app.state.regions = load_regions()
    app.state.storage = get_storage_backend()

    pg_url = os.getenv("DATABASE_URL", "")
    pool = None
    if pg_url:
        app.state.conversation_graph, pool = await create_conversation_graph(pg_url)
    else:
        app.state.conversation_graph = None

    yield

    if pool is not None:
        await pool.close()


app = FastAPI(title="AI Crop Advisor", lifespan=lifespan)
app.include_router(auth_router)
app.mount("/static", StaticFiles(directory="app/static"), name="static")
app.mount("/images", StaticFiles(directory="app/storage/images"), name="images")
templates = Jinja2Templates(directory="app/templates")


def _humanize_name(value: str) -> str:
    parts = [part for part in value.replace("_", " ").split() if part]
    return " ".join(part.capitalize() for part in parts)


@app.get("/", response_class=HTMLResponse)
def home(request: Request) -> HTMLResponse:
    scope = request.app.state.scope
    regions = request.app.state.regions
    return templates.TemplateResponse(
        request=request,
        name="index.html",
        context={
            "request": request,
            "crop_options": [
                {"value": crop, "label": _humanize_name(crop)}
                for crop in scope["crops"]
            ],
            "district_options": [
                {
                    "value": district,
                    "label": _humanize_name(district),
                    "climate_label": _humanize_name(info["climate_zone"]),
                }
                for district, info in regions.items()
            ],
            "languages": scope["languages"],
        },
    )


@app.get("/login", response_class=HTMLResponse)
def login_page(request: Request) -> HTMLResponse:
    return templates.TemplateResponse(request=request, name="login.html", context={"request": request})


@app.get("/signup", response_class=HTMLResponse)
def signup_page(request: Request) -> HTMLResponse:
    return templates.TemplateResponse(request=request, name="signup.html", context={"request": request})


@app.get("/api/v1/health")
async def health(db: Annotated[AsyncSession, Depends(get_db)]) -> dict:
    await db.execute(text("SELECT 1"))
    return {"status": "ok", "db": "up", "service": "ai-crop-advisor"}


@app.get("/api/v1/db-info")
async def db_info() -> dict:
    return db_runtime_info()


@app.post("/api/v1/diagnose", response_model=DiagnosisResponse)
async def diagnose(
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User | None, Depends(get_current_user)] = None,
    crop: str = Form(...),
    district: str = Form(...),
    language: str = Form("simple_en"),
    description: str = Form(...),
    photos: List[UploadFile] = File(default=[]),
) -> DiagnosisResponse:
    scope = request.app.state.scope
    regions = request.app.state.regions
    diagnosis_service: DiagnosisService = request.app.state.diagnosis_service
    storage = request.app.state.storage

    if not crop.strip():
        raise HTTPException(status_code=400, detail="Crop is required.")
    if district not in regions:
        raise HTTPException(status_code=400, detail="Unsupported district.")
    if language not in scope["languages"]:
        raise HTTPException(status_code=400, detail="Unsupported language.")

    image_inputs = []
    for p in photos:
        if p.filename:
            content = await p.read()
            if content:
                validate_image(content, p.filename)
                image_inputs.append({"file_name": p.filename, "content": content})
    file_names = [img["file_name"] for img in image_inputs]
    diagnoses, treatments, prevention, safety, suppliers, escalation, questions, meta = await diagnosis_service.diagnose(
        crop=crop,
        district=district,
        description=description,
        images=image_inputs,
    )

    case_id = str(uuid4())
    await create_case(
        db,
        case_id=case_id,
        crop=crop,
        district=district,
        language=language,
        description=description,
        top_confidence=meta["top_confidence"],
        escalation_needed=escalation.needed,
        claude_used=meta.get("claude_used", False),
    )
    for img in image_inputs:
        key, content_type = await storage.save(img["content"], img["file_name"])
        await create_image_record(
            db,
            case_id=case_id,
            original_filename=img["file_name"],
            storage_key=key,
            content_type=content_type,
            size_bytes=len(img["content"]),
        )

    if escalation.needed and "Call cooperative agronomist" not in safety:
        safety.append("Call cooperative agronomist if spread increases in 24-48 hours.")

    # Seed a conversation thread with the diagnosis so the user can follow up
    thread_id = str(uuid4())
    graph = request.app.state.conversation_graph
    if graph is not None:
        if suppliers:
            supplier_lines = "\n".join(
                f"  • {s.name} — Phone: {s.phone} — Address: {s.address}"
                for s in suppliers
            )
            supplier_section = f"\nLocal suppliers near {district}:\n{supplier_lines}\n"
        else:
            supplier_section = f"\nNo matching local suppliers were found in {district}.\n"

        diagnosis_summary = (
            f"I have diagnosed your {crop} crop in {district}. "
            f"Climate: {meta['climate_zone']}. Soil: {meta['soil_summary']}.\n"
            f"Top diagnosis: {diagnoses[0].condition if diagnoses else 'unknown'} "
            f"(confidence: {diagnoses[0].confidence if diagnoses else 0:.0%}).\n"
            f"Recommended treatments: {'; '.join(t.action for t in treatments[:2])}.\n"
            f"Prevention tips: {'; '.join(prevention[:2])}.{supplier_section}"
            "You can now ask me any follow-up questions about this diagnosis."
        )
        config = {"configurable": {"thread_id": thread_id}}
        await graph.aupdate_state(
            config,
            {"messages": [AIMessage(content=diagnosis_summary)]},
            as_node="call_model",
        )

    if current_user is not None:
        await create_user_conversation(
            db,
            user_id=current_user.id,
            thread_id=thread_id,
            title=f"{crop.capitalize()} · {district} — {diagnoses[0].condition.replace('_', ' ').title() if diagnoses else 'Diagnosis'}",
            crop=crop,
            district=district,
            description=description,
            language=language,
            case_id=case_id,
        )

    return DiagnosisResponse(
        crop=crop,
        district=district,
        climate_zone=meta["climate_zone"],
        soil_summary=meta["soil_summary"],
        diagnoses=diagnoses,
        treatments=treatments,
        prevention=prevention,
        safety_notes=safety,
        suppliers=suppliers,
        escalation=escalation,
        next_questions=questions,
        thread_id=thread_id,
    )


@app.post("/api/v1/feedback")
async def submit_feedback(
    payload: FeedbackRequest, db: Annotated[AsyncSession, Depends(get_db)]
) -> dict:
    allowed = {"improved", "no_change", "worse"}
    if payload.outcome not in allowed:
        raise HTTPException(status_code=400, detail="Invalid outcome.")
    await append_feedback(
        db,
        case_id=payload.case_id,
        outcome=payload.outcome,
        notes=payload.notes,
    )
    return {"ok": True}


@app.get("/api/v1/pilot-metrics", response_model=PilotMetrics)
async def pilot_metrics(db: Annotated[AsyncSession, Depends(get_db)]) -> PilotMetrics:
    data = await build_pilot_metrics(db)
    data.pop("claude_usage_rate", None)
    return PilotMetrics(**data)


@app.post("/api/v1/chat", response_model=ChatResponse)
async def chat_endpoint(
    payload: ChatRequest,
    request: Request,
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User | None, Depends(get_current_user)] = None,
) -> ChatResponse:
    graph = request.app.state.conversation_graph
    if graph is None:
        raise HTTPException(status_code=503, detail="Conversation service unavailable (no DATABASE_URL).")

    is_new_thread = not payload.thread_id
    thread_id = payload.thread_id or str(uuid4())

    if is_new_thread and payload.context:
        config = {"configurable": {"thread_id": thread_id}}
        await graph.aupdate_state(
            config,
            {"messages": [AIMessage(content=payload.context)]},
            as_node="call_model",
        )

    reply, history = await chat(graph, thread_id, payload.message)

    if current_user is not None and is_new_thread:
        await create_user_conversation(
            db,
            user_id=current_user.id,
            thread_id=thread_id,
            title=payload.message[:80],
        )

    return ChatResponse(
        thread_id=thread_id,
        response=reply,
        history=[ChatMessage(role=m["role"], content=m["content"]) for m in history],
    )


@app.get("/api/v1/chat/{thread_id}", response_model=ChatResponse)
async def chat_history(thread_id: str, request: Request) -> ChatResponse:
    graph = request.app.state.conversation_graph
    if graph is None:
        raise HTTPException(status_code=503, detail="Conversation service unavailable (no DATABASE_URL).")

    history = await get_history(graph, thread_id)
    return ChatResponse(
        thread_id=thread_id,
        response="",
        history=[ChatMessage(role=m["role"], content=m["content"]) for m in history],
    )


@app.get("/api/v1/conversations", response_model=List[ConversationSummary])
async def list_conversations(
    db: Annotated[AsyncSession, Depends(get_db)],
    current_user: Annotated[User, Depends(get_current_user)],
) -> List[ConversationSummary]:
    if current_user is None:
        raise HTTPException(status_code=401, detail="Not authenticated.")
    rows = await get_user_conversations(db, current_user.id)
    return [ConversationSummary(**r) for r in rows]
