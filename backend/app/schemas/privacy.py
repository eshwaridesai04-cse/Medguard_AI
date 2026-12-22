import uuid
from datetime import datetime
from typing import Optional

from pydantic import BaseModel, ConfigDict


class PrivacyEncryptionStatusDTO(BaseModel):
    algorithm: str
    active_encrypted_reports_count: int
    encrypted_extraction_blobs_count: int
    encrypted_chat_messages_count: int = 0
    key_storage_policy: str
    at_rest_storage_isolated: bool


class PrivacyRlsStatusDTO(BaseModel):
    runtime_role: Optional[str] = None
    bypass_rls: Optional[bool] = None
    rls_enforced: bool
    transaction_local_isolation: bool


class PrivacyStorageSummaryDTO(BaseModel):
    total_active_reports: int
    soft_deleted_reports_count: int
    total_measurements: int
    confirmed_measurements_count: int
    unconfirmed_measurements_count: int
    verified_reports_count: int
    active_health_conversations_count: int = 0


class PrivacyConsentSummaryDTO(BaseModel):
    active_granted_consents_count: int
    revoked_or_expired_consents_count: int
    shared_with_me_active_count: int
    read_only_enforced: bool


class PrivacyAuditSummaryDTO(BaseModel):
    total_recorded_events: int
    authorized_family_access_count: int
    denied_security_events_count: int
    last_login_at: Optional[datetime] = None


class PrivacyRetentionPolicyDTO(BaseModel):
    report_deletion_behavior: str
    audit_log_retention_note: str
    limitations: list[str]


class PrivacyDashboardResponse(BaseModel):
    patient_id: uuid.UUID
    generated_at: datetime
    encryption_status: PrivacyEncryptionStatusDTO
    rls_protection: PrivacyRlsStatusDTO
    storage_summary: PrivacyStorageSummaryDTO
    consent_summary: PrivacyConsentSummaryDTO
    audit_summary: PrivacyAuditSummaryDTO
    retention_and_deletion_policy: PrivacyRetentionPolicyDTO


class PrivacyAuditEventDTO(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    action: str
    resource_type: str
    resource_id: Optional[uuid.UUID] = None
    outcome: str
    timestamp: datetime
    actor_relationship: str  # self | authorized_family | external_or_unauthorized | system_or_unknown


class PrivacyAccessHistoryResponse(BaseModel):
    patient_id: uuid.UUID
    total_events: int
    events: list[PrivacyAuditEventDTO]


class PrivacySecurityEventsResponse(BaseModel):
    patient_id: uuid.UUID
    total_security_events: int
    denied_attempts_count: int
    events: list[PrivacyAuditEventDTO]


class PrivacyConsentDetailDTO(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    patient_id: uuid.UUID
    authorized_user_id: uuid.UUID
    authorized_user_email: Optional[str] = None
    purpose: Optional[str] = None
    relationship_label: Optional[str] = None
    access_scope: str
    permitted_actions: str
    target_report_id: Optional[uuid.UUID] = None
    granted_at: datetime
    expires_at: Optional[datetime] = None
    revoked_at: Optional[datetime] = None
    family_access_status: Optional[str] = None
    is_active: bool
    status_label: str  # active | revoked | expired


class PrivacyConsentListResponse(BaseModel):
    granted_by_me: list[PrivacyConsentDetailDTO]
    shared_with_me: list[PrivacyConsentDetailDTO]
