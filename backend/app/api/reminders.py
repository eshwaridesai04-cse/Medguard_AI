from datetime import datetime, timedelta, timezone
import uuid
from typing import Literal, Optional

from fastapi import APIRouter, Depends, Query, status
from fastapi.responses import Response
from sqlalchemy.orm import Session

from app.core.security import get_current_patient_profile, get_current_user
from app.database.connection import get_db
from app.models.patient_profile import PatientProfile
from app.models.user import User
from app.schemas.reminder import (
    ReminderCreateRequest,
    ReminderDeleteResponse,
    ReminderResponse,
    ReminderUpdateRequest,
)
from app.services.audit_service import record_audit_log
from app.services.reminder_service import (
    _fetch_owned_reminder,
    complete_patient_reminder,
    create_patient_reminder,
    delete_patient_reminder,
    list_patient_reminders,
    update_patient_reminder,
)

router = APIRouter(prefix="/api/reminders", tags=["Follow-Up & Appointment Reminders"])


@router.get("/", response_model=list[ReminderResponse])
def get_reminders(
    status_filter: Optional[Literal["scheduled", "needs_confirmation", "completed", "cancelled"]] = Query(
        default=None,
        alias="status",
    ),
    current_user: User = Depends(get_current_user),
    patient_profile: PatientProfile = Depends(get_current_patient_profile),
    db: Session = Depends(get_db),
) -> list[ReminderResponse]:
    """List follow-up & appointment reminders owned strictly by the authenticated patient."""
    items = list_patient_reminders(
        db,
        current_user=current_user,
        patient_profile=patient_profile,
        status_filter=status_filter,
    )
    return [ReminderResponse.from_orm_with_display(item) for item in items]


@router.post("/", response_model=ReminderResponse, status_code=status.HTTP_201_CREATED)
def create_reminder(
    payload: ReminderCreateRequest,
    current_user: User = Depends(get_current_user),
    patient_profile: PatientProfile = Depends(get_current_patient_profile),
    db: Session = Depends(get_db),
) -> ReminderResponse:
    """Create a doctor follow-up, lab recheck, or wellness appointment reminder."""
    reminder = create_patient_reminder(
        db,
        current_user=current_user,
        patient_profile=patient_profile,
        payload=payload,
    )
    return ReminderResponse.from_orm_with_display(reminder)


@router.patch("/{reminder_id}", response_model=ReminderResponse)
def patch_reminder(
    reminder_id: uuid.UUID,
    payload: ReminderUpdateRequest,
    current_user: User = Depends(get_current_user),
    patient_profile: PatientProfile = Depends(get_current_patient_profile),
    db: Session = Depends(get_db),
) -> ReminderResponse:
    """Update one of the authenticated patient's reminders."""
    reminder = update_patient_reminder(
        db,
        current_user=current_user,
        patient_profile=patient_profile,
        reminder_id=reminder_id,
        payload=payload,
    )
    return ReminderResponse.from_orm_with_display(reminder)


@router.post("/{reminder_id}/complete", response_model=ReminderResponse)
def complete_reminder(
    reminder_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    patient_profile: PatientProfile = Depends(get_current_patient_profile),
    db: Session = Depends(get_db),
) -> ReminderResponse:
    """Mark one of the authenticated patient's reminders as completed."""
    reminder = complete_patient_reminder(
        db,
        current_user=current_user,
        patient_profile=patient_profile,
        reminder_id=reminder_id,
    )
    return ReminderResponse.from_orm_with_display(reminder)


@router.delete("/{reminder_id}", response_model=ReminderDeleteResponse)
def remove_reminder(
    reminder_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    patient_profile: PatientProfile = Depends(get_current_patient_profile),
    db: Session = Depends(get_db),
) -> ReminderDeleteResponse:
    """Delete an owned reminder permanently."""
    deleted_id = delete_patient_reminder(
        db,
        current_user=current_user,
        patient_profile=patient_profile,
        reminder_id=reminder_id,
    )
    return ReminderDeleteResponse(deleted=True, reminder_id=deleted_id)


def _ics_escape(value: str) -> str:
    return (
        value.replace("\\", "\\\\")
        .replace("\r\n", "\\n")
        .replace("\n", "\\n")
        .replace(";", "\\;")
        .replace(",", "\\,")
    )


@router.get("/{reminder_id}/calendar.ics")
def download_reminder_calendar_ics(
    reminder_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    patient_profile: PatientProfile = Depends(get_current_patient_profile),
    db: Session = Depends(get_db),
) -> Response:
    """
    Generate an RFC 5545 .ics calendar event for an owned follow-up reminder so
    patients can add it to Apple Calendar, Google Calendar, or other phone calendars.
    Uses a deterministic UID per reminder to prevent duplicate imports and keeps
    descriptions minimal (never dumps full medical report contents).
    """
    reminder = _fetch_owned_reminder(
        db,
        current_user=current_user,
        patient_profile=patient_profile,
        reminder_id=reminder_id,
    )
    sched = (
        reminder.scheduled_at.replace(tzinfo=timezone.utc)
        if reminder.scheduled_at.tzinfo is None
        else reminder.scheduled_at.astimezone(timezone.utc)
    )
    # Create an all-day event when scheduled at the default 09:00 UTC placeholder (no explicit time)
    is_all_day = sched.hour in (0, 9) and sched.minute == 0 and sched.second == 0
    dtstamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")

    summary = f"MedGuard AI - {reminder.title}"
    desc_lines = [
        "Follow-up Type: " + reminder.reminder_type.replace("_", " "),
        f"Source: {'AI-generated from medical report' if reminder.source_type == 'ai_generated' else 'Patient reminder'}",
    ]
    if reminder.source_report_id:
        desc_lines.append(f"Report Reference: {reminder.source_report_id}")
    if reminder.source_instruction:
        desc_lines.append(f"Instruction: {reminder.source_instruction[:240]}")
    description = "\n".join(desc_lines)

    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//MedGuard AI//Follow-Up Reminder//EN",
        "CALSCALE:GREGORIAN",
        "METHOD:PUBLISH",
        "BEGIN:VEVENT",
        f"UID:medguard-reminder-{reminder.id}@medguard.local",
        f"DTSTAMP:{dtstamp}",
    ]
    if is_all_day:
        d_start = sched.date()
        d_end = d_start + timedelta(days=1)
        lines.append(f"DTSTART;VALUE=DATE:{d_start.strftime('%Y%m%d')}")
        lines.append(f"DTEND;VALUE=DATE:{d_end.strftime('%Y%m%d')}")
    else:
        dt_end = sched + timedelta(minutes=30)
        lines.append(f"DTSTART:{sched.strftime('%Y%m%dT%H%M%SZ')}")
        lines.append(f"DTEND:{dt_end.strftime('%Y%m%dT%H%M%SZ')}")

    lines.extend([
        f"SUMMARY:{_ics_escape(summary)}",
        f"DESCRIPTION:{_ics_escape(description)}",
        "STATUS:CANCELLED" if reminder.status == "cancelled" else "STATUS:CONFIRMED",
        "END:VEVENT",
        "END:VCALENDAR",
    ])
    ics_body = "\r\n".join(lines) + "\r\n"

    record_audit_log(
        db,
        actor_user_id=current_user.id,
        action="reminder_calendar_exported",
        resource_type="reminders",
        resource_id=reminder.id,
        outcome="success",
    )
    return Response(
        content=ics_body,
        media_type="text/calendar; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="medguard-followup-{reminder.id}.ics"'
        },
    )

