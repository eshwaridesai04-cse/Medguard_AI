import logging
import uuid
from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai.followup_extractor import (
    ExtractedFollowUpInstruction,
    extract_followup_instructions,
)
from app.database.connection import set_rls_user_context
from app.models.patient_profile import PatientProfile
from app.models.reminder import Reminder
from app.models.report import Report
from app.models.user import User
from app.services.audit_service import record_audit_log

logger = logging.getLogger("medguard.followup")


def _compute_display_status(reminder: Reminder) -> str:
    if reminder.status == "completed":
        return "Completed"
    if reminder.status == "cancelled":
        return "Cancelled"
    if reminder.needs_confirmation or reminder.status == "needs_confirmation":
        return "Needs Confirmation"
    now = datetime.now(timezone.utc)
    sched = reminder.scheduled_at
    if sched.tzinfo is None:
        sched = sched.replace(tzinfo=timezone.utc)
    if sched <= now:
        return "Due"
    return "Upcoming"


def sync_auto_followup_reminders_for_report(
    db: Session,
    *,
    current_user: User,
    patient_profile: PatientProfile,
    report: Report,
    extracted_text: str,
) -> tuple[list[Reminder], list[Reminder], list[ExtractedFollowUpInstruction]]:
    """
    Analyze extracted report text for explicit follow-up instructions and safely
    create or reconcile AI-generated reminders in PostgreSQL without duplicating
    existing reminders or altering manual patient reminders.

    Returns: (created_reminders, reconciled_reminders, extracted_instructions)
    """
    instructions, _anchor = extract_followup_instructions(extracted_text)
    if not instructions:
        record_audit_log(
            db,
            actor_user_id=current_user.id,
            action="followup_extraction_completed",
            resource_type="reports",
            resource_id=report.id,
            outcome="success",
        )
        return [], [], []

    set_rls_user_context(db, current_user.id)

    # Fetch existing AI-generated reminders for this patient to prevent duplicates
    # across reprocessing or re-uploading the same report.
    existing_ai_reminders = list(
        db.execute(
            select(Reminder).where(
                Reminder.patient_id == patient_profile.id,
                Reminder.source_type == "ai_generated",
            )
        )
        .scalars()
        .all()
    )
    by_fingerprint: dict[str, Reminder] = {
        r.instruction_fingerprint: r
        for r in existing_ai_reminders
        if r.instruction_fingerprint
    }

    created: list[Reminder] = []
    reconciled: list[Reminder] = []

    for inst in instructions:
        existing = by_fingerprint.get(inst.fingerprint)
        if existing is not None:
            # Reconcile linkage without overwriting completed/cancelled/manual statuses
            if existing.source_report_id is None:
                existing.source_report_id = report.id
            reconciled.append(existing)
            continue

        # For ambiguous items with no reliable date, store conservative timestamp + needs_confirmation flag
        scheduled_at = inst.resolved_date or (
            report.uploaded_at.replace(tzinfo=timezone.utc)
            if report.uploaded_at.tzinfo is None
            else report.uploaded_at.astimezone(timezone.utc)
        )
        status_val = "needs_confirmation" if inst.needs_confirmation else "scheduled"

        reminder = Reminder(
            patient_id=patient_profile.id,
            source_report_id=report.id,
            title=inst.title,
            description=inst.description,
            reminder_type=inst.reminder_type,
            scheduled_at=scheduled_at,
            status=status_val,
            source_type="ai_generated",
            source_instruction=inst.original_instruction,
            related_test=inst.related_test,
            doctor_or_department=inst.doctor_or_department,
            extraction_confidence=inst.extraction_confidence,
            needs_confirmation=inst.needs_confirmation,
            instruction_fingerprint=inst.fingerprint,
        )
        db.add(reminder)
        db.flush()
        by_fingerprint[inst.fingerprint] = reminder
        created.append(reminder)

    if created or reconciled:
        db.commit()
        set_rls_user_context(db, current_user.id)
        for r in created:
            db.refresh(r)
        for r in reconciled:
            db.refresh(r)

    for r in created:
        record_audit_log(
            db,
            actor_user_id=current_user.id,
            action="auto_reminder_created",
            resource_type="reminders",
            resource_id=r.id,
            outcome="success",
        )
    if reconciled:
        record_audit_log(
            db,
            actor_user_id=current_user.id,
            action="auto_reminder_reconciled",
            resource_type="reports",
            resource_id=report.id,
            outcome="success",
        )

    logger.info(
        "Follow-up extraction completed (report_id=%s, found=%d, created=%d, reconciled=%d)",
        report.id,
        len(instructions),
        len(created),
        len(reconciled),
    )
    return created, reconciled, instructions


def list_report_followup_reminders(
    db: Session,
    *,
    current_user: User,
    patient_id: uuid.UUID,
    report_id: uuid.UUID,
) -> list[Reminder]:
    set_rls_user_context(db, current_user.id)
    stmt = (
        select(Reminder)
        .where(
            Reminder.patient_id == patient_id,
            Reminder.source_report_id == report_id,
        )
        .order_by(Reminder.scheduled_at.asc())
    )
    return list(db.execute(stmt).scalars().all())


def build_followup_notification_message(created_count: int, needs_confirmation_count: int) -> Optional[str]:
    if created_count <= 0 and needs_confirmation_count <= 0:
        return None
    if created_count > 0 and needs_confirmation_count == 0:
        return (
            "MedGuard identified a follow-up instruction in your medical report and added it to your reminders."
            if created_count == 1
            else f"MedGuard identified {created_count} follow-up instructions in your medical report and added them to your reminders."
        )
    return (
        "MedGuard identified a follow-up instruction that needs date confirmation before scheduling."
    )
