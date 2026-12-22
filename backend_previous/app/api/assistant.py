from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.assistant.health_assistant import answer_health_question, list_assistant_topics
from app.core.database import get_db
from app.models.privacy import HealthReminder
from app.models.user import User
from app.schemas.api_schemas import AssistantAskRequest, ReminderCreateRequest
from app.security.auth import get_current_user

router = APIRouter(prefix="/api", tags=["Health Assistant & Reminders"])


@router.get("/assistant/topics")
def get_topics(
    lang: str = Query(default="en", pattern="^(en|kn|hi)$"),
    current_user: User = Depends(get_current_user),
):
    return {"language": lang, "topics": list_assistant_topics(lang)}


@router.post("/assistant/ask")
def ask_assistant(
    payload: AssistantAskRequest,
    current_user: User = Depends(get_current_user),
):
    return answer_health_question(payload.query, lang=payload.language)


@router.get("/reminders")
def list_reminders(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    rows = (
        db.query(HealthReminder)
        .filter(HealthReminder.patient_id == current_user.id)
        .order_by(HealthReminder.schedule_date.asc(), HealthReminder.schedule_time.asc())
        .all()
    )
    return {
        "reminders": [
            {
                "id": r.id,
                "title": r.title,
                "reminder_type": r.reminder_type,
                "schedule_date": r.schedule_date,
                "schedule_time": r.schedule_time,
                "notes": r.notes,
                "is_active": r.is_active,
            }
            for r in rows
        ]
    }


@router.post("/reminders", status_code=status.HTTP_201_CREATED)
def create_reminder(
    payload: ReminderCreateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    rem = HealthReminder(
        patient_id=current_user.id,
        title=payload.title.strip(),
        reminder_type=payload.reminder_type,
        schedule_date=payload.schedule_date,
        schedule_time=payload.schedule_time,
        notes=payload.notes,
    )
    db.add(rem)
    db.commit()
    db.refresh(rem)
    return {
        "id": rem.id,
        "title": rem.title,
        "reminder_type": rem.reminder_type,
        "schedule_date": rem.schedule_date,
        "schedule_time": rem.schedule_time,
        "notes": rem.notes,
        "is_active": rem.is_active,
    }


@router.delete("/reminders/{reminder_id}")
def delete_reminder(
    reminder_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    rem = db.query(HealthReminder).filter(HealthReminder.id == reminder_id).first()
    if not rem or rem.patient_id != current_user.id:
        raise HTTPException(status_code=404, detail="Reminder not found.")
    db.delete(rem)
    db.commit()
    return {"deleted": True, "reminder_id": reminder_id}
