import re
import uuid
from datetime import date, datetime
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator

_EMAIL_REGEX = re.compile(r"^[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+$")
_LANGUAGE_ALIASES = {
    "en": "en",
    "english": "en",
    "kn": "kn",
    "kannada": "kn",
    "hi": "hi",
    "hindi": "hi",
}


def _normalize_language(value: str) -> str:
    cleaned = value.strip().lower()
    if cleaned not in _LANGUAGE_ALIASES:
        raise ValueError("Preferred language must be English ('en'), Kannada ('kn'), or Hindi ('hi').")
    return _LANGUAGE_ALIASES[cleaned]


def _validate_password_policy(password: str) -> str:
    if len(password) < 8 or len(password) > 128:
        raise ValueError("Password must be between 8 and 128 characters long.")
    if not re.search(r"[A-Z]", password):
        raise ValueError("Password must contain at least one uppercase letter.")
    if not re.search(r"[a-z]", password):
        raise ValueError("Password must contain at least one lowercase letter.")
    if not re.search(r"\d", password):
        raise ValueError("Password must contain at least one digit.")
    if not re.search(r"[^A-Za-z0-9\s]", password):
        raise ValueError("Password must contain at least one special character.")
    return password


class UserRegisterRequest(BaseModel):
    """Patient registration payload; extra fields (role, id, status) are strictly forbidden."""

    model_config = ConfigDict(extra="forbid")

    email: str = Field(..., min_length=5, max_length=255)
    password: str = Field(..., min_length=8, max_length=128)
    full_name: str = Field(..., min_length=2, max_length=255)
    date_of_birth: Optional[date] = None
    preferred_language: str = Field(default="en")

    @field_validator("email")
    @classmethod
    def validate_email(cls, v: str) -> str:
        cleaned = v.strip().lower()
        if not _EMAIL_REGEX.match(cleaned):
            raise ValueError("Please provide a valid email address.")
        return cleaned

    @field_validator("full_name")
    @classmethod
    def validate_full_name(cls, v: str) -> str:
        cleaned = " ".join(v.strip().split())
        if len(cleaned) < 2:
            raise ValueError("Full name must be at least 2 characters.")
        return cleaned

    @field_validator("password")
    @classmethod
    def validate_password(cls, v: str) -> str:
        return _validate_password_policy(v)

    @field_validator("preferred_language")
    @classmethod
    def validate_language(cls, v: str) -> str:
        return _normalize_language(v)


class UserLoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: str = Field(..., min_length=4, max_length=255)
    password: str = Field(..., min_length=1, max_length=128)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, v: str) -> str:
        return v.strip().lower()


class UserPublicResponse(BaseModel):
    """Safe user DTO; never exposes password_hash."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    email: str
    role: str
    account_status: str
    created_at: datetime


class PatientProfileUpsertRequest(BaseModel):
    """Accepts only profile fields; patient identity is always derived from verified JWT."""

    model_config = ConfigDict(extra="forbid")

    full_name: Optional[str] = Field(default=None, min_length=2, max_length=255)
    date_of_birth: Optional[date] = None
    gender: Optional[str] = Field(default=None, max_length=32)
    preferred_language: str = Field(default="en")

    @field_validator("preferred_language")
    @classmethod
    def validate_language(cls, v: str) -> str:
        return _normalize_language(v)


class AuthProfileUpdateRequest(BaseModel):
    """Permitted fields a patient may update on PUT /api/auth/me; blocks IDOR/mass-assignment."""

    model_config = ConfigDict(extra="forbid")

    full_name: Optional[str] = Field(default=None, min_length=2, max_length=255)
    date_of_birth: Optional[date] = None
    gender: Optional[str] = Field(default=None, max_length=32)
    preferred_language: Optional[str] = None

    @field_validator("full_name")
    @classmethod
    def clean_full_name(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        cleaned = " ".join(v.strip().split())
        if len(cleaned) < 2:
            raise ValueError("Full name must be at least 2 characters.")
        return cleaned

    @field_validator("preferred_language")
    @classmethod
    def validate_optional_language(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        return _normalize_language(v)


class PatientProfileResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    user_id: uuid.UUID
    full_name: str
    date_of_birth: Optional[date] = None
    gender: Optional[str] = None
    preferred_language: str
    created_at: datetime
    updated_at: datetime


class AuthTokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserPublicResponse
    profile: Optional[PatientProfileResponse] = None


class AuthenticatedPatientMeResponse(BaseModel):
    user: UserPublicResponse
    profile: PatientProfileResponse


class LogoutResponse(BaseModel):
    logged_out: bool
    detail: str


class ReportMetadataResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    patient_id: uuid.UUID
    original_filename: str
    storage_key: str
    file_checksum: str
    mime_type: str
    file_size: int
    processing_status: str
    uploaded_at: datetime
    deleted_at: Optional[datetime] = None


class MeasurementResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    patient_id: uuid.UUID
    report_id: uuid.UUID
    test_name: str
    numerical_value: Optional[float] = None
    original_value_text: str
    unit: Optional[str] = None
    reference_min: Optional[float] = None
    reference_max: Optional[float] = None
    measured_at: Optional[datetime] = None
    extraction_confidence: Optional[float] = None
    patient_confirmed: bool
    created_at: datetime


class HealthHistorySeriesResponse(BaseModel):
    test_name: str
    unit: Optional[str] = None
    readings_count: int
    measurements: list[MeasurementResponse]


class HealthHistoryResponse(BaseModel):
    patient_id: uuid.UUID
    reports_count: int
    measurements_count: int
    reports: list[ReportMetadataResponse]
    series: list[HealthHistorySeriesResponse]
