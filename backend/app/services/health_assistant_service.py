import logging
import uuid
from datetime import datetime, timezone
from typing import Optional

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.ai.health_assistant_engine import (
    HealthAssistantReply,
    generate_health_assistant_reply,
    identify_intent,
)
from app.ai.longitudinal_engine import (
    RawLongitudinalMeasurement,
    build_all_parameter_summaries,
)
from app.core.config import get_settings
from app.database.connection import set_rls_user_context
from app.models.health_assistant import HealthConversation, HealthMessage
from app.models.measurement import Measurement
from app.models.patient_profile import PatientProfile
from app.models.report import Report
from app.models.user import User
from app.services.encryption_service import (
    DecryptionIntegrityError,
    EncryptionConfigurationError,
    decrypt_stored_chat_message,
    delete_stored_report_blob,
    encrypt_and_store_chat_message,
)

logger = logging.getLogger("medguard.health_assistant")


def _to_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _fetch_confirmed_patient_context_lines(
    db: Session,
    *,
    current_user: User,
    patient_profile: PatientProfile,
) -> list[str]:
    """
    Retrieve strictly confirmed, non-deleted longitudinal measurement summaries
    belonging exclusively to the authenticated patient under PostgreSQL RLS.
    Never reads unconfirmed OCR rows or another patient's data.
    """
    set_rls_user_context(db, current_user.id)
    active_reports = {
        r.id: r
        for r in db.execute(
            select(Report).where(
                Report.patient_id == patient_profile.id,
                Report.deleted_at.is_(None),
            )
        )
        .scalars()
        .all()
    }
    if not active_reports:
        return []

    confirmed_meas = list(
        db.execute(
            select(Measurement).where(
                Measurement.patient_id == patient_profile.id,
                Measurement.patient_confirmed.is_(True),
                Measurement.needs_manual_confirmation.is_(False),
                Measurement.report_id.in_(set(active_reports.keys())),
            )
        )
        .scalars()
        .all()
    )
    if not confirmed_meas:
        return []

    raw_recs = [
        RawLongitudinalMeasurement(
            measurement_id=m.id,
            report_id=m.report_id,
            report_filename=active_reports[m.report_id].original_filename,
            report_uploaded_at=_to_utc(active_reports[m.report_id].uploaded_at),
            raw_test_name=m.test_name,
            numerical_value=m.numerical_value,
            original_value_text=m.original_value_text,
            unit=m.unit,
            reference_min=m.reference_min,
            reference_max=m.reference_max,
            reference_range_text=m.reference_range_text,
            measured_at=m.measured_at,
            extraction_confidence=m.extraction_confidence,
            needs_manual_confirmation=m.needs_manual_confirmation,
            patient_confirmed=m.patient_confirmed,
            confirmation_notes=m.confirmation_notes,
        )
        for m in confirmed_meas
    ]
    summaries = build_all_parameter_summaries(raw_recs)
    lines: list[str] = []
    for s in summaries[:6]:
        if s.latest_confirmed_value is None:
            continue
        dt_lbl = s.latest_date.strftime("%Y-%m-%d") if s.latest_date else "unknown date"
        range_lbl = s.latest_reference_status.replace("_", " ")
        lines.append(
            f"{s.parameter}: {s.latest_confirmed_value:g} {s.latest_unit or ''} ({dt_lbl}, {range_lbl})"
        )
    return lines


def get_owned_conversation_or_raise(
    db: Session,
    *,
    current_user: User,
    patient_profile: PatientProfile,
    conversation_id: uuid.UUID,
) -> HealthConversation:
    """
    Fetch an owned conversation under PostgreSQL RLS.
    Returns 404 if soft-deleted by owner; 403 if inaccessible/owned by another patient.
    """
    set_rls_user_context(db, current_user.id)
    conv = db.execute(
        select(HealthConversation).where(
            HealthConversation.id == conversation_id,
            HealthConversation.patient_id == patient_profile.id,
        )
    ).scalar_one_or_none()

    if conv is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied: you are not authorized to access this conversation.",
        )
    if conv.deleted_at is not None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Conversation not found.",
        )
    return conv


def process_health_assistant_chat(
    db: Session,
    *,
    current_user: User,
    patient_profile: PatientProfile,
    message: str,
    language: str,
    conversation_id: Optional[uuid.UUID],
    use_personal_context: bool,
) -> tuple[HealthConversation, HealthMessage, HealthMessage, HealthAssistantReply]:
    """
    Execute safe health assistant inference, encrypt user & assistant messages with
    AES-256-GCM at rest, and persist conversation metadata under PostgreSQL RLS.
    Never logs sensitive message text.
    """
    max_chars = get_settings().HEALTH_ASSISTANT_MAX_MESSAGE_CHARS
    if len(message) > max_chars:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"Message exceeds maximum allowed length of {max_chars} characters.",
        )

    set_rls_user_context(db, current_user.id)
    if conversation_id is not None:
        conv = get_owned_conversation_or_raise(
            db,
            current_user=current_user,
            patient_profile=patient_profile,
            conversation_id=conversation_id,
        )
    else:
        conv = None

    intent_hint = identify_intent(message)
    personal_lines: list[str] = []
    if use_personal_context or intent_hint.wants_personal_context:
        personal_lines = _fetch_confirmed_patient_context_lines(
            db, current_user=current_user, patient_profile=patient_profile
        )

    reply = generate_health_assistant_reply(
        message=message,
        language=language,
        confirmed_personal_context=personal_lines,
        use_personal_context_requested=use_personal_context,
    )

    now_utc = datetime.now(timezone.utc)
    created_new_conv = conv is None
    if conv is None:
        conv = HealthConversation(
            id=uuid.uuid4(),
            patient_id=patient_profile.id,
            language=language,
            topic_label=reply.detected_topic or "general_wellness",
            created_at=now_utc,
            updated_at=now_utc,
        )
    else:
        conv.language = language
        if reply.detected_topic:
            conv.topic_label = reply.detected_topic
        conv.updated_at = now_utc

    user_msg_id = uuid.uuid4()
    asst_msg_id = uuid.uuid4()

    try:
        user_enc, user_sum = encrypt_and_store_chat_message(
            message,
            message_id=user_msg_id,
            conversation_id=conv.id,
            patient_id=patient_profile.id,
        )
        asst_enc, asst_sum = encrypt_and_store_chat_message(
            reply.reply_text,
            message_id=asst_msg_id,
            conversation_id=conv.id,
            patient_id=patient_profile.id,
        )
    except EncryptionConfigurationError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Encryption service is not configured for storing conversation messages.",
        ) from exc

    user_msg = HealthMessage(
        id=user_msg_id,
        conversation_id=conv.id,
        patient_id=patient_profile.id,
        sender_role="user",
        language=language,
        intent=reply.intent,
        detected_topic=reply.detected_topic,
        is_emergency=reply.is_emergency,
        used_personal_context=False,
        safety_check_passed=True,
        storage_key=user_enc.storage_key,
        encryption_nonce=user_enc.encryption_nonce,
        encryption_tag=user_enc.encryption_tag,
        content_checksum=user_sum,
    )
    asst_msg = HealthMessage(
        id=asst_msg_id,
        conversation_id=conv.id,
        patient_id=patient_profile.id,
        sender_role="assistant",
        language=language,
        intent=reply.intent,
        detected_topic=reply.detected_topic,
        is_emergency=reply.is_emergency,
        used_personal_context=reply.used_personal_context,
        safety_check_passed=reply.safety_check_passed,
        storage_key=asst_enc.storage_key,
        encryption_nonce=asst_enc.encryption_nonce,
        encryption_tag=asst_enc.encryption_tag,
        content_checksum=asst_sum,
    )

    set_rls_user_context(db, current_user.id)
    try:
        if created_new_conv:
            db.add(conv)
            db.flush()
        db.add(user_msg)
        db.add(asst_msg)
        db.commit()
        set_rls_user_context(db, current_user.id)
        db.refresh(conv)
        db.refresh(user_msg)
        db.refresh(asst_msg)
    except Exception:
        db.rollback()
        delete_stored_report_blob(user_enc.storage_key)
        delete_stored_report_blob(asst_enc.storage_key)
        raise

    # Never log message contents or symptom details
    logger.info(
        "Health assistant turn saved (conv_id=%s, intent=%s, lang=%s, emergency=%s)",
        conv.id,
        reply.intent,
        language,
        reply.is_emergency,
    )
    return conv, user_msg, asst_msg, reply


def list_owned_conversations(
    db: Session,
    *,
    current_user: User,
    patient_profile: PatientProfile,
) -> list[tuple[HealthConversation, int]]:
    """List non-deleted conversations owned strictly by the authenticated patient."""
    set_rls_user_context(db, current_user.id)
    convs = list(
        db.execute(
            select(HealthConversation)
            .where(
                HealthConversation.patient_id == patient_profile.id,
                HealthConversation.deleted_at.is_(None),
            )
            .order_by(HealthConversation.updated_at.desc())
        )
        .scalars()
        .all()
    )
    counts = dict(
        db.execute(
            select(HealthMessage.conversation_id, func.count(HealthMessage.id))
            .where(HealthMessage.patient_id == patient_profile.id)
            .group_by(HealthMessage.conversation_id)
        ).all()
    )
    return [(c, int(counts.get(c.id, 0))) for c in convs]


def get_owned_conversation_detail(
    db: Session,
    *,
    current_user: User,
    patient_profile: PatientProfile,
    conversation_id: uuid.UUID,
) -> tuple[HealthConversation, list[tuple[HealthMessage, str]]]:
    """Decrypt and return all messages in an owned conversation."""
    conv = get_owned_conversation_or_raise(
        db,
        current_user=current_user,
        patient_profile=patient_profile,
        conversation_id=conversation_id,
    )
    msgs = list(
        db.execute(
            select(HealthMessage)
            .where(
                HealthMessage.conversation_id == conv.id,
                HealthMessage.patient_id == patient_profile.id,
            )
            .order_by(HealthMessage.created_at.asc())
        )
        .scalars()
        .all()
    )

    decrypted: list[tuple[HealthMessage, str]] = []
    for m in msgs:
        try:
            text = decrypt_stored_chat_message(
                storage_key=m.storage_key,
                encryption_nonce=m.encryption_nonce,
                encryption_tag=m.encryption_tag,
                message_id=m.id,
                conversation_id=conv.id,
                patient_id=patient_profile.id,
                expected_checksum=m.content_checksum,
            )
        except (DecryptionIntegrityError, EncryptionConfigurationError) as exc:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Encrypted conversation message integrity check failed.",
            ) from exc
        decrypted.append((m, text))
    return conv, decrypted


def delete_owned_conversation(
    db: Session,
    *,
    current_user: User,
    patient_profile: PatientProfile,
    conversation_id: uuid.UUID,
) -> None:
    """Soft-delete conversation and purge all encrypted message blobs from private storage."""
    conv = get_owned_conversation_or_raise(
        db,
        current_user=current_user,
        patient_profile=patient_profile,
        conversation_id=conversation_id,
    )
    keys = list(
        db.execute(
            select(HealthMessage.storage_key).where(
                HealthMessage.conversation_id == conv.id,
                HealthMessage.patient_id == patient_profile.id,
            )
        )
        .scalars()
        .all()
    )
    conv.deleted_at = datetime.now(timezone.utc)
    db.commit()
    for skey in keys:
        delete_stored_report_blob(skey)
