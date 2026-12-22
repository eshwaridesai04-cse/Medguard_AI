"""SQLAlchemy 2.0 ORM models imported here for Alembic metadata discovery."""

from app.models.audit import AuditLog
from app.models.auth_session import AuthSession, LoginAttempt
from app.models.consent import ConsentRecord, FamilyAccess
from app.models.explanation import ReportExplanation
from app.models.health_assistant import HealthConversation, HealthMessage
from app.models.measurement import Measurement
from app.models.patient_profile import PatientProfile
from app.models.reminder import Reminder
from app.models.report import Report, ReportExtraction
from app.models.user import User
from app.models.verification import (
    DocumentFingerprint,
    ModelEvaluation,
    ModelRegistry,
    VerificationEvidence,
    VerificationResult,
    VerificationRuleVersion,
)

__all__ = [
    "AuditLog",
    "AuthSession",
    "ConsentRecord",
    "DocumentFingerprint",
    "FamilyAccess",
    "HealthConversation",
    "HealthMessage",
    "LoginAttempt",
    "Measurement",
    "ModelEvaluation",
    "ModelRegistry",
    "PatientProfile",
    "Reminder",
    "Report",
    "ReportExplanation",
    "ReportExtraction",
    "User",
    "VerificationEvidence",
    "VerificationResult",
    "VerificationRuleVersion",
]
