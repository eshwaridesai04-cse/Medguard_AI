import uuid
from datetime import datetime
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.services.translation_service import normalize_explanation_language


class HealthAssistantChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    message: str = Field(..., min_length=1, max_length=1000)
    conversation_id: Optional[uuid.UUID] = None
    language: Optional[str] = Field(default=None, max_length=16)
    use_personal_context: bool = False

    @field_validator("message")
    @classmethod
    def validate_non_empty_message(cls, v: str) -> str:
        cleaned = " ".join(v.strip().split())
        if not cleaned:
            raise ValueError("Message cannot be empty or whitespace only.")
        return cleaned

    @field_validator("language")
    @classmethod
    def validate_language(cls, v: Optional[str]) -> Optional[str]:
        if v is None or not v.strip():
            return None
        return normalize_explanation_language(v)


class HealthAssistantMessageDTO(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    sender_role: str
    content: str
    language: str
    intent: str
    detected_topic: Optional[str] = None
    is_emergency: bool
    used_personal_context: bool
    safety_check_passed: bool
    created_at: datetime


class HealthAssistantChatResponse(BaseModel):
    conversation_id: uuid.UUID
    user_message_id: uuid.UUID
    assistant_message_id: uuid.UUID
    language: str
    intent: str
    detected_topic: Optional[str] = None
    is_emergency: bool
    safety_refusal: bool
    used_personal_context: bool
    personal_context_summary: list[str] = Field(default_factory=list)
    reply: str
    disclaimer: str
    kb_version: str
    ai_provider_status: str
    safety_check_passed: bool


class HealthConversationSummaryDTO(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    patient_id: uuid.UUID
    language: str
    topic_label: str
    message_count: int
    created_at: datetime
    updated_at: datetime


class HealthConversationDetailResponse(BaseModel):
    conversation: HealthConversationSummaryDTO
    messages: list[HealthAssistantMessageDTO]


class HealthConversationDeleteResponse(BaseModel):
    deleted: bool
    conversation_id: uuid.UUID
    detail: str
