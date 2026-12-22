import uuid
from datetime import datetime
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator

ALLOWED_REMINDER_TYPES = (
    "doctor_follow_up",
    "appointment",
    "lab_recheck",
    "general_wellness",
)

ALLOWED_REMINDER_STATUSES = (
    "scheduled",
    "needs_confirmation",
    "completed",
    "cancelled",
)


class ReminderCreateRequest(BaseModel):
    title: str = Field(..., min_length=2, max_length=255)
    description: Optional[str] = Field(default=None, max_length=1000)
    reminder_type: Literal[
        "doctor_follow_up",
        "appointment",
        "lab_recheck",
        "general_wellness",
    ] = Field(default="doctor_follow_up")
    scheduled_at: datetime

    @field_validator("title")
    @classmethod
    def normalize_title(cls, v: str) -> str:
        cleaned = " ".join(v.strip().split())
        if len(cleaned) < 2:
            raise ValueError("Reminder title must contain at least 2 visible characters.")
        return cleaned

    @field_validator("description")
    @classmethod
    def normalize_description(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        cleaned = " ".join(v.strip().split())
        return cleaned or None


class ReminderUpdateRequest(BaseModel):
    title: Optional[str] = Field(default=None, min_length=2, max_length=255)
    description: Optional[str] = Field(default=None, max_length=1000)
    reminder_type: Optional[
        Literal[
            "doctor_follow_up",
            "appointment",
            "lab_recheck",
            "general_wellness",
        ]
    ] = None
    scheduled_at: Optional[datetime] = None
    status: Optional[Literal["scheduled", "needs_confirmation", "completed", "cancelled"]] = None

    @field_validator("title")
    @classmethod
    def normalize_title(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        cleaned = " ".join(v.strip().split())
        if len(cleaned) < 2:
            raise ValueError("Reminder title must contain at least 2 visible characters.")
        return cleaned

    @field_validator("description")
    @classmethod
    def normalize_description(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        cleaned = " ".join(v.strip().split())
        return cleaned or None


class ReminderResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    patient_id: uuid.UUID
    source_report_id: Optional[uuid.UUID] = None
    title: str
    description: Optional[str]
    reminder_type: str
    scheduled_at: datetime
    status: str
    source_type: str = "manual"
    source_instruction: Optional[str] = None
    related_test: Optional[str] = None
    doctor_or_department: Optional[str] = None
    extraction_confidence: Optional[float] = None
    needs_confirmation: bool = False
    display_status: str = "Upcoming"

    @classmethod
    def from_orm_with_display(cls, obj: object) -> "ReminderResponse":
        dto = cls.model_validate(obj)
        from datetime import datetime as _dt, timezone as _tz

        if dto.status == "completed":
            dto.display_status = "Completed"
        elif dto.status == "cancelled":
            dto.display_status = "Cancelled"
        elif dto.needs_confirmation or dto.status == "needs_confirmation":
            dto.display_status = "Needs Confirmation"
        else:
            now = _dt.now(_tz.utc)
            sched = dto.scheduled_at if dto.scheduled_at.tzinfo else dto.scheduled_at.replace(tzinfo=_tz.utc)
            dto.display_status = "Due" if sched <= now else "Upcoming"
        return dto


class ReminderDeleteResponse(BaseModel):
    deleted: bool
    reminder_id: uuid.UUID


class ReportFollowUpSummaryResponse(BaseModel):
    report_id: uuid.UUID
    notification_message: Optional[str] = None
    auto_reminders_created: int = 0
    auto_reminders_reconciled: int = 0
    reminders: list[ReminderResponse] = Field(default_factory=list)

