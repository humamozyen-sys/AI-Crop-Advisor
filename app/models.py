from typing import List, Optional

from pydantic import BaseModel


# ── Auth models ──────────────────────────────────────────────────────────────

class SignupRequest(BaseModel):
    email: str
    password: str


class VerifyEmailRequest(BaseModel):
    email: str
    code: str


class LoginRequest(BaseModel):
    email: str
    password: str


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"


class UserInfo(BaseModel):
    id: str
    email: str
    name: Optional[str] = None
    is_verified: bool


class UpdateProfileRequest(BaseModel):
    name: str


class UpdatePasswordRequest(BaseModel):
    current_password: str
    new_password: str


class ConversationSummary(BaseModel):
    thread_id: str
    title: str
    created_at: str
    crop: Optional[str] = None
    district: Optional[str] = None
    description: Optional[str] = None
    language: Optional[str] = None
    image_urls: List[str] = []


# ── Chat models ───────────────────────────────────────────────────────────────

class ChatMessage(BaseModel):
    role: str   # "user" | "assistant"
    content: str


class ChatRequest(BaseModel):
    thread_id: Optional[str] = None
    message: str
    context: Optional[str] = None  # injected as first assistant turn if thread is new


class ChatResponse(BaseModel):
    thread_id: str
    response: str
    history: List[ChatMessage]


class DiagnosisItem(BaseModel):
    condition: str
    confidence: float
    confidence_label: str
    why: List[str]


class TreatmentOption(BaseModel):
    tier: str
    category: str
    action: str


class Supplier(BaseModel):
    name: str
    phone: str
    address: str
    district: str


class Escalation(BaseModel):
    needed: bool
    reason: Optional[str] = None


class DiagnosisResponse(BaseModel):
    crop: str
    district: str
    climate_zone: str
    soil_summary: str
    diagnoses: List[DiagnosisItem]
    treatments: List[TreatmentOption]
    prevention: List[str]
    safety_notes: List[str]
    suppliers: List[Supplier]
    escalation: Escalation
    next_questions: List[str]
    thread_id: Optional[str] = None  # conversation thread for follow-up chat


class FeedbackRequest(BaseModel):
    case_id: str
    outcome: str
    notes: Optional[str] = None


class PilotMetrics(BaseModel):
    total_cases: int
    avg_top_confidence: float
    escalation_rate: float
    feedback_count: int
    improvement_rate: float
