from typing import Optional
from pydantic import BaseModel, Field


class RegisterRequest(BaseModel):
    email: str = Field(..., min_length=4, max_length=255)
    full_name: str = Field(..., min_length=2, max_length=255)
    password: str = Field(..., min_length=8, max_length=128)
    role: str = Field(default="patient")  # patient | doctor
    preferred_language: str = Field(default="en")  # en | kn | hi
    phone: Optional[str] = None
    date_of_birth: Optional[str] = None


class LoginRequest(BaseModel):
    email: str
    password: str


class LanguagePreferenceRequest(BaseModel):
    preferred_language: str = Field(..., pattern="^(en|kn|hi)$")


class UserResponse(BaseModel):
    id: int
    email: str
    full_name: str
    role: str
    preferred_language: str
    phone: Optional[str] = None
    date_of_birth: Optional[str] = None


class AuthResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserResponse


class ConsentCreateRequest(BaseModel):
    grantee_email: str = Field(..., min_length=4, max_length=255)
    scope: str = Field(default="read_reports", pattern="^(read_reports|read_trends|full)$")
    purpose: Optional[str] = Field(default="Medical consultation")
    expires_in_days: int = Field(default=30, ge=1, le=365)


class AssistantAskRequest(BaseModel):
    query: str = Field(..., min_length=2, max_length=500)
    language: str = Field(default="en", pattern="^(en|kn|hi)$")


class ReminderCreateRequest(BaseModel):
    title: str = Field(..., min_length=2, max_length=255)
    reminder_type: str = Field(default="follow_up")
    schedule_date: str = Field(..., min_length=8, max_length=32)
    schedule_time: str = Field(default="09:00", max_length=16)
    notes: Optional[str] = None
