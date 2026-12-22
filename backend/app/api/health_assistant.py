import uuid
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.core.security import get_current_patient_profile, get_current_user
from app.database.connection import get_db
from app.models.patient_profile import PatientProfile
from app.models.user import User
from app.schemas.health_assistant import (
    HealthAssistantChatRequest,
    HealthAssistantChatResponse,
    HealthAssistantMessageDTO,
    HealthConversationDeleteResponse,
    HealthConversationDetailResponse,
    HealthConversationSummaryDTO,
)
from app.services.audit_service import record_audit_log
from app.services.health_assistant_service import (
    delete_owned_conversation,
    get_owned_conversation_detail,
    list_owned_conversations,
    process_health_assistant_chat,
)
from app.services.translation_service import normalize_explanation_language

router = APIRouter(prefix="/api/health-assistant", tags=["AI-Based Basic Health Assistant"])


def _resolve_chat_language(requested: Optional[str], profile: PatientProfile) -> str:
    if requested:
        return requested
    try:
        return normalize_explanation_language(profile.preferred_language)
    except ValueError:
        return "en"


@router.post("/chat", response_model=HealthAssistantChatResponse)
def health_assistant_chat(
    payload: HealthAssistantChatRequest,
    current_user: User = Depends(get_current_user),
    patient_profile: PatientProfile = Depends(get_current_patient_profile),
    db: Session = Depends(get_db),
) -> HealthAssistantChatResponse:
    """
    Ask the educational MedGuard Basic Health Assistant a non-emergency symptom,
    wellness, or general medicine question in English (en), Kannada (kn), or Hindi (hi).
    Patient identity is derived strictly from the JWT.
    """
    resolved_lang = _resolve_chat_language(payload.language, patient_profile)
    try:
        conv, user_msg, asst_msg, reply = process_health_assistant_chat(
            db,
            current_user=current_user,
            patient_profile=patient_profile,
            message=payload.message,
            language=resolved_lang,
            conversation_id=payload.conversation_id,
            use_personal_context=payload.use_personal_context,
        )
    except HTTPException as exc:
        if exc.status_code == status.HTTP_403_FORBIDDEN and payload.conversation_id is not None:
            record_audit_log(
                db,
                actor_user_id=current_user.id,
                action="health_conversation_access_denied",
                resource_type="health_conversations",
                resource_id=payload.conversation_id,
                outcome="denied",
            )
        raise

    record_audit_log(
        db,
        actor_user_id=current_user.id,
        action="health_assistant_chat_turn",
        resource_type="health_conversations",
        resource_id=conv.id,
        outcome="success",
    )
    return HealthAssistantChatResponse(
        conversation_id=conv.id,
        user_message_id=user_msg.id,
        assistant_message_id=asst_msg.id,
        language=reply.language,
        intent=reply.intent,
        detected_topic=reply.detected_topic,
        is_emergency=reply.is_emergency,
        safety_refusal=reply.safety_refusal,
        used_personal_context=reply.used_personal_context,
        personal_context_summary=reply.personal_context_items,
        reply=reply.reply_text,
        disclaimer=reply.disclaimer,
        kb_version=reply.kb_version,
        ai_provider_status=reply.ai_provider_status,
        safety_check_passed=reply.safety_check_passed,
    )


@router.get("/conversations", response_model=list[HealthConversationSummaryDTO])
def list_health_conversations(
    current_user: User = Depends(get_current_user),
    patient_profile: PatientProfile = Depends(get_current_patient_profile),
    db: Session = Depends(get_db),
) -> list[HealthConversationSummaryDTO]:
    """List non-deleted health assistant conversations owned by the authenticated patient."""
    pairs = list_owned_conversations(
        db, current_user=current_user, patient_profile=patient_profile
    )
    record_audit_log(
        db,
        actor_user_id=current_user.id,
        action="health_conversations_listed",
        resource_type="patient_profiles",
        resource_id=patient_profile.id,
        outcome="success",
    )
    return [
        HealthConversationSummaryDTO(
            id=c.id,
            patient_id=c.patient_id,
            language=c.language,
            topic_label=c.topic_label,
            message_count=cnt,
            created_at=c.created_at,
            updated_at=c.updated_at,
        )
        for c, cnt in pairs
    ]


@router.get("/conversations/{conversation_id}", response_model=HealthConversationDetailResponse)
def get_health_conversation(
    conversation_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    patient_profile: PatientProfile = Depends(get_current_patient_profile),
    db: Session = Depends(get_db),
) -> HealthConversationDetailResponse:
    """Decrypt and retrieve an owned health assistant conversation."""
    try:
        conv, msgs = get_owned_conversation_detail(
            db,
            current_user=current_user,
            patient_profile=patient_profile,
            conversation_id=conversation_id,
        )
    except HTTPException as exc:
        if exc.status_code == status.HTTP_403_FORBIDDEN:
            record_audit_log(
                db,
                actor_user_id=current_user.id,
                action="health_conversation_access_denied",
                resource_type="health_conversations",
                resource_id=conversation_id,
                outcome="denied",
            )
        raise

    record_audit_log(
        db,
        actor_user_id=current_user.id,
        action="health_conversation_viewed",
        resource_type="health_conversations",
        resource_id=conv.id,
        outcome="success",
    )
    return HealthConversationDetailResponse(
        conversation=HealthConversationSummaryDTO(
            id=conv.id,
            patient_id=conv.patient_id,
            language=conv.language,
            topic_label=conv.topic_label,
            message_count=len(msgs),
            created_at=conv.created_at,
            updated_at=conv.updated_at,
        ),
        messages=[
            HealthAssistantMessageDTO(
                id=m.id,
                sender_role=m.sender_role,
                content=plaintext,
                language=m.language,
                intent=m.intent,
                detected_topic=m.detected_topic,
                is_emergency=m.is_emergency,
                used_personal_context=m.used_personal_context,
                safety_check_passed=m.safety_check_passed,
                created_at=m.created_at,
            )
            for m, plaintext in msgs
        ],
    )


@router.delete("/conversations/{conversation_id}", response_model=HealthConversationDeleteResponse)
def delete_health_conversation(
    conversation_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    patient_profile: PatientProfile = Depends(get_current_patient_profile),
    db: Session = Depends(get_db),
) -> HealthConversationDeleteResponse:
    """Soft-delete an owned conversation and purge encrypted chat message blobs."""
    try:
        delete_owned_conversation(
            db,
            current_user=current_user,
            patient_profile=patient_profile,
            conversation_id=conversation_id,
        )
    except HTTPException as exc:
        if exc.status_code == status.HTTP_403_FORBIDDEN:
            record_audit_log(
                db,
                actor_user_id=current_user.id,
                action="health_conversation_delete_denied",
                resource_type="health_conversations",
                resource_id=conversation_id,
                outcome="denied",
            )
        raise

    record_audit_log(
        db,
        actor_user_id=current_user.id,
        action="health_conversation_deleted",
        resource_type="health_conversations",
        resource_id=conversation_id,
        outcome="success",
    )
    return HealthConversationDeleteResponse(
        deleted=True,
        conversation_id=conversation_id,
        detail="Conversation deleted and encrypted messages purged.",
    )
