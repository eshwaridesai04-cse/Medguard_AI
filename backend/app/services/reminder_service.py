import re
import uuid
from datetime import datetime, timezone
from typing import Optional

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.connection import set_rls_user_context
from app.models.patient_profile import PatientProfile
from app.models.reminder import Reminder
from app.models.user import User
from app.schemas.reminder import ReminderCreateRequest, ReminderUpdateRequest
from app.services.audit_service import record_audit_log

# Safety rule: reject attempts to store medication prescriptions or dosage schedules in reminders
_MEDICATION_PRESCRIPTION_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\b\d+(?:\.\d+)?\s*(?:mg|mcg|ml|iu)\b", re.IGNORECASE),
    re.compile(
        r"\b(?:take|consume|administer|swallow)\s+\d+\s*(?:tablet|tablets|pill|pills|capsule|capsules|drops?)\b",
        re.IGNORECASE,
    ),
    re.compile(
        r"\b(?:twice|thrice|3\s*times|2\s*times)\s+(?:a\s+)?daily\b|\b(?:bid|tid|qid|od|hs)\s+dosage\b",
        re.IGNORECASE,
    ),
    re.compile(r"\b(?:prescribe|prescription\s+schedule|antibiotic\s+course)\b", re.IGNORECASE),
)


def _to_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _validate_non_prescription_content(title: Optional[str], description: Optional[str]) -> None:
    combined = " ".join(part for part in (title, description) if part)
    for pat in _MEDICATION_PRESCRIPTION_PATTERNS:
        if pat.search(combined):
            raise HTTPException(
                status_code=422,
                detail=(
                    "Follow-up reminders are strictly for doctor visits, lab rechecks, or wellness "
                    "appointments — medication dosages or prescription schedules cannot be created here."
                ),
            )


def _fetch_owned_reminder(
    db: Session,
    *,
    current_user: User,
    patient_profile: PatientProfile,
    reminder_id: uuid.UUID,
    audit_action_on_deny: str = "reminder_access_denied",
) -> Reminder:
    set_rls_user_context(db, current_user.id)
    reminder = db.execute(
        select(Reminder).where(
            Reminder.id == reminder_id,
            Reminder.patient_id == patient_profile.id,
        )
    ).scalar_one_or_none()
    if reminder is None:
        record_audit_log(
            db,
            actor_user_id=current_user.id,
            action=audit_action_on_deny,
            resource_type="reminders",
            resource_id=reminder_id,
            outcome="denied",
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Reminder not found or access denied.",
        )
    return reminder


def list_patient_reminders(
    db: Session,
    *,
    current_user: User,
    patient_profile: PatientProfile,
    status_filter: Optional[str] = None,
) -> list[Reminder]:
    set_rls_user_context(db, current_user.id)
    stmt = select(Reminder).where(Reminder.patient_id == patient_profile.id)
    if status_filter is not None:
        stmt = stmt.where(Reminder.status == status_filter)
    stmt = stmt.order_by(Reminder.scheduled_at.asc())
    return list(db.execute(stmt).scalars().all())


def create_patient_reminder(
    db: Session,
    *,
    current_user: User,
    patient_profile: PatientProfile,
    payload: ReminderCreateRequest,
) -> Reminder:
    _validate_non_prescription_content(payload.title, payload.description)
    set_rls_user_context(db, current_user.id)

    reminder = Reminder(
        patient_id=patient_profile.id,
        title=payload.title,
        description=payload.description,
        reminder_type=payload.reminder_type,
        scheduled_at=_to_utc(payload.scheduled_at),
        status="scheduled",
    )
    db.add(reminder)
    db.flush()
    db.commit()
    set_rls_user_context(db, current_user.id)
    db.refresh(reminder)

    record_audit_log(
        db,
        actor_user_id=current_user.id,
        action="reminder_created",
        resource_type="reminders",
        resource_id=reminder.id,
        outcome="success",
    )
    return reminder


def update_patient_reminder(
    db: Session,
    *,
    current_user: User,
    patient_profile: PatientProfile,
    reminder_id: uuid.UUID,
    payload: ReminderUpdateRequest,
) -> Reminder:
    reminder = _fetch_owned_reminder(
        db,
        current_user=current_user,
        patient_profile=patient_profile,
        reminder_id=reminder_id,
    )
    next_title = payload.title if payload.title is not None else reminder.title
    next_desc = payload.description if payload.description is not None else reminder.description
    _validate_non_prescription_content(next_title, next_desc)

    set_rls_user_context(db, current_user.id)
    if payload.title is not None:
        reminder.title = payload.title
    if payload.description is not None:
        reminder.description = payload.description
    if payload.reminder_type is not None:
        reminder.reminder_type = payload.reminder_type
    if payload.scheduled_at is not None:
        reminder.scheduled_at = _to_utc(payload.scheduled_at)
    if payload.status is not None:
        reminder.status = payload.status
        if payload.status == "scheduled":
            reminder.needs_confirmation = False
        elif payload.status == "completed":
            reminder.needs_confirmation = False

    db.commit()
    set_rls_user_context(db, current_user.id)
    db.refresh(reminder)

    record_audit_log(
        db,
        actor_user_id=current_user.id,
        action="reminder_updated",
        resource_type="reminders",
        resource_id=reminder.id,
        outcome="success",
    )
    return reminder


def complete_patient_reminder(
    db: Session,
    *,
    current_user: User,
    patient_profile: PatientProfile,
    reminder_id: uuid.UUID,
) -> Reminder:
    reminder = _fetch_owned_reminder(
        db,
        current_user=current_user,
        patient_profile=patient_profile,
        reminder_id=reminder_id,
    )
    set_rls_user_context(db, current_user.id)
    reminder.status = "completed"
    db.commit()
    set_rls_user_context(db, current_user.id)
    db.refresh(reminder)

    record_audit_log(
        db,
        actor_user_id=current_user.id,
        action="reminder_completed",
        resource_type="reminders",
        resource_id=reminder.id,
        outcome="success",
    )
    return reminder


def delete_patient_reminder(
    db: Session,
    *,
    current_user: User,
    patient_profile: PatientProfile,
    reminder_id: uuid.UUID,
) -> uuid.UUID:
    reminder = _fetch_owned_reminder(
        db,
        current_user=current_user,
        patient_profile=patient_profile,
        reminder_id=reminder_id,
    )
    set_rls_user_context(db, current_user.id)
    deleted_id = reminder.id
    db.delete(reminder)
    db.commit()

    record_audit_log(
        db,
        actor_user_id=current_user.id,
        action="reminder_deleted",
        resource_type="reminders",
        resource_id=deleted_id,
        outcome="success",
    )
    return deleted_id
