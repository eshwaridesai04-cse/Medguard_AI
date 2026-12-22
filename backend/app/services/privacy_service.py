import uuid
from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.database.connection import set_rls_user_context
from app.models.audit import AuditLog
from app.models.consent import ConsentRecord, FamilyAccess
from app.models.health_assistant import HealthConversation, HealthMessage
from app.models.measurement import Measurement
from app.models.patient_profile import PatientProfile
from app.models.report import Report, ReportExtraction
from app.models.user import User
from app.schemas.privacy import (
    PrivacyAccessHistoryResponse,
    PrivacyAuditEventDTO,
    PrivacyAuditSummaryDTO,
    PrivacyConsentDetailDTO,
    PrivacyConsentListResponse,
    PrivacyConsentSummaryDTO,
    PrivacyDashboardResponse,
    PrivacyEncryptionStatusDTO,
    PrivacyRetentionPolicyDTO,
    PrivacyRlsStatusDTO,
    PrivacySecurityEventsResponse,
    PrivacyStorageSummaryDTO,
)
from app.services.consent_service import is_consent_active

_SECURITY_ACTIONS = {
    "patient_registered",
    "user_logged_in",
    "user_login_failed",
    "inactive_account_login_blocked",
    "user_logged_out",
    "auth_profile_updated",
    "consent_granted",
    "consent_revoked",
    "consent_view_denied",
    "consent_revoke_denied",
    "consent_grant_rejected",
    "report_deleted",
    "report_delete_denied",
    "report_download_denied",
    "report_view_denied",
    "report_process_denied",
    "report_verify_denied",
    "report_manual_review_denied",
    "report_explanation_generate_denied",
    "report_explanation_view_denied",
    "report_upload_rejected",
    "longitudinal_access_denied",
    "health_conversation_access_denied",
    "health_conversation_delete_denied",
    "health_conversation_deleted",
    "reminder_created",
    "reminder_updated",
    "reminder_completed",
    "reminder_deleted",
    "reminder_access_denied",
    "auto_reminder_created",
    "auto_reminder_reconciled",
    "followup_extraction_completed",
}


def _to_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _consent_status_label(consent: ConsentRecord, now: datetime) -> tuple[bool, str]:
    if consent.revoked_at is not None:
        return False, "revoked"
    if consent.expires_at is not None and _to_utc(consent.expires_at) <= now:
        return False, "expired"
    return True, "active"


def _build_consent_detail_dto(
    db: Session,
    consent: ConsentRecord,
    *,
    now: datetime,
) -> PrivacyConsentDetailDTO:
    auth_user = db.execute(
        select(User.email).where(User.id == consent.authorized_user_id)
    ).scalar_one_or_none()
    fa_status = db.execute(
        select(FamilyAccess.access_status).where(FamilyAccess.consent_id == consent.id)
    ).scalar_one_or_none()
    active_flag, status_lbl = _consent_status_label(consent, now)
    if active_flag and fa_status and fa_status != "active":
        active_flag = False
        status_lbl = fa_status
    return PrivacyConsentDetailDTO(
        id=consent.id,
        patient_id=consent.patient_id,
        authorized_user_id=consent.authorized_user_id,
        authorized_user_email=auth_user,
        purpose=consent.purpose,
        relationship_label=consent.relationship_label,
        access_scope=consent.access_scope,
        permitted_actions=consent.permitted_actions,
        target_report_id=consent.target_report_id,
        granted_at=consent.granted_at,
        expires_at=consent.expires_at,
        revoked_at=consent.revoked_at,
        family_access_status=fa_status,
        is_active=active_flag,
        status_label=status_lbl,
    )


def list_privacy_consents(
    db: Session,
    *,
    current_user: User,
    patient_profile: PatientProfile,
    active_only: bool = False,
) -> PrivacyConsentListResponse:
    """List consents granted by or shared with the authenticated user under PostgreSQL RLS."""
    set_rls_user_context(db, current_user.id)
    now_utc = datetime.now(timezone.utc)

    granted = list(
        db.execute(
            select(ConsentRecord)
            .where(ConsentRecord.patient_id == patient_profile.id)
            .order_by(ConsentRecord.granted_at.desc())
        )
        .scalars()
        .all()
    )
    shared = list(
        db.execute(
            select(ConsentRecord)
            .where(ConsentRecord.authorized_user_id == current_user.id)
            .order_by(ConsentRecord.granted_at.desc())
        )
        .scalars()
        .all()
    )

    granted_dtos = [_build_consent_detail_dto(db, c, now=now_utc) for c in granted]
    shared_dtos = [_build_consent_detail_dto(db, c, now=now_utc) for c in shared]

    if active_only:
        granted_dtos = [d for d in granted_dtos if d.is_active]
        shared_dtos = [d for d in shared_dtos if d.is_active]

    return PrivacyConsentListResponse(granted_by_me=granted_dtos, shared_with_me=shared_dtos)


def get_privacy_consent_detail(
    db: Session,
    consent: ConsentRecord,
) -> PrivacyConsentDetailDTO:
    return _build_consent_detail_dto(db, consent, now=datetime.now(timezone.utc))


def _classify_actor_relationship(
    event: AuditLog,
    *,
    current_user_id: uuid.UUID,
    consented_user_ids: set[uuid.UUID],
) -> str:
    if event.actor_user_id is None:
        return "system_or_unknown"
    if event.actor_user_id == current_user_id:
        return "self"
    if event.outcome == "denied" or event.action.endswith("_denied") or event.action.endswith("_rejected"):
        return "external_or_unauthorized"
    if event.actor_user_id in consented_user_ids or "consent" in event.action:
        return "authorized_family"
    return "external_or_unauthorized"


def fetch_privacy_access_history(
    db: Session,
    *,
    current_user: User,
    patient_profile: PatientProfile,
    limit: int = 50,
    only_external: bool = False,
) -> PrivacyAccessHistoryResponse:
    """Retrieve chronological non-sensitive audit events visible to the patient under RLS."""
    set_rls_user_context(db, current_user.id)

    consented_user_ids = set(
        db.execute(
            select(ConsentRecord.authorized_user_id).where(
                ConsentRecord.patient_id == patient_profile.id
            )
        )
        .scalars()
        .all()
    )

    events = list(
        db.execute(
            select(AuditLog).order_by(AuditLog.timestamp.desc()).limit(max(limit * 2, 100))
        )
        .scalars()
        .all()
    )

    dtos: list[PrivacyAuditEventDTO] = []
    for ev in events:
        rel = _classify_actor_relationship(
            ev, current_user_id=current_user.id, consented_user_ids=consented_user_ids
        )
        if only_external and rel == "self":
            continue
        dtos.append(
            PrivacyAuditEventDTO(
                id=ev.id,
                action=ev.action,
                resource_type=ev.resource_type,
                resource_id=ev.resource_id,
                outcome=ev.outcome,
                timestamp=ev.timestamp,
                actor_relationship=rel,
            )
        )
        if len(dtos) >= limit:
            break

    return PrivacyAccessHistoryResponse(
        patient_id=patient_profile.id,
        total_events=len(dtos),
        events=dtos,
    )


def fetch_privacy_security_events(
    db: Session,
    *,
    current_user: User,
    patient_profile: PatientProfile,
    limit: int = 50,
) -> PrivacySecurityEventsResponse:
    """Retrieve security events (logins, logouts, consent changes, deletions, denied requests)."""
    set_rls_user_context(db, current_user.id)
    consented_user_ids = set(
        db.execute(
            select(ConsentRecord.authorized_user_id).where(
                ConsentRecord.patient_id == patient_profile.id
            )
        )
        .scalars()
        .all()
    )

    rows = list(
        db.execute(
            select(AuditLog)
            .where((AuditLog.action.in_(_SECURITY_ACTIONS)) | (AuditLog.outcome == "denied"))
            .order_by(AuditLog.timestamp.desc())
            .limit(limit)
        )
        .scalars()
        .all()
    )

    dtos: list[PrivacyAuditEventDTO] = []
    denied_cnt = 0
    for ev in rows:
        if ev.outcome == "denied":
            denied_cnt += 1
        dtos.append(
            PrivacyAuditEventDTO(
                id=ev.id,
                action=ev.action,
                resource_type=ev.resource_type,
                resource_id=ev.resource_id,
                outcome=ev.outcome,
                timestamp=ev.timestamp,
                actor_relationship=_classify_actor_relationship(
                    ev, current_user_id=current_user.id, consented_user_ids=consented_user_ids
                ),
            )
        )

    return PrivacySecurityEventsResponse(
        patient_id=patient_profile.id,
        total_security_events=len(dtos),
        denied_attempts_count=denied_cnt,
        events=dtos,
    )


def build_privacy_dashboard(
    db: Session,
    *,
    current_user: User,
    patient_profile: PatientProfile,
) -> PrivacyDashboardResponse:
    """
    Build live privacy dashboard metrics strictly from PostgreSQL under active RLS.
    Never returns hardcoded statistics or medical report contents.
    """
    set_rls_user_context(db, current_user.id)
    now_utc = datetime.now(timezone.utc)

    # Query PostgreSQL role privilege dynamically
    role_info = db.execute(
        text("SELECT current_user, rolbypassrls FROM pg_roles WHERE rolname = current_user")
    ).first()
    runtime_role = str(role_info[0]) if role_info else None
    bypass_rls = bool(role_info[1]) if role_info else None

    owned_reports = list(
        db.execute(select(Report).where(Report.patient_id == patient_profile.id))
        .scalars()
        .all()
    )
    active_reports = [r for r in owned_reports if r.deleted_at is None]
    deleted_reports = [r for r in owned_reports if r.deleted_at is not None]
    verified_count = sum(
        1 for r in active_reports if r.verification_status != "pending_verification"
    )

    active_report_ids = {r.id for r in active_reports}
    extraction_blobs_count = 0
    if active_report_ids:
        extraction_blobs_count = int(
            db.execute(
                select(func.count(ReportExtraction.id)).where(
                    ReportExtraction.report_id.in_(active_report_ids),
                    ~ReportExtraction.extracted_text_storage_key.like("failed_%"),
                )
            ).scalar()
            or 0
        )

    owned_measurements = list(
        db.execute(
            select(Measurement).where(Measurement.patient_id == patient_profile.id)
        )
        .scalars()
        .all()
    )
    active_meas = [m for m in owned_measurements if m.report_id in active_report_ids]
    confirmed_cnt = sum(1 for m in active_meas if m.patient_confirmed)
    unconfirmed_cnt = len(active_meas) - confirmed_cnt

    granted_consents = list(
        db.execute(
            select(ConsentRecord).where(ConsentRecord.patient_id == patient_profile.id)
        )
        .scalars()
        .all()
    )
    shared_consents = list(
        db.execute(
            select(ConsentRecord).where(ConsentRecord.authorized_user_id == current_user.id)
        )
        .scalars()
        .all()
    )

    active_granted = sum(1 for c in granted_consents if is_consent_active(c, now=now_utc))
    inactive_granted = len(granted_consents) - active_granted
    active_shared = sum(1 for c in shared_consents if is_consent_active(c, now=now_utc))

    active_conv_ids = list(
        db.execute(
            select(HealthConversation.id).where(
                HealthConversation.patient_id == patient_profile.id,
                HealthConversation.deleted_at.is_(None),
            )
        )
        .scalars()
        .all()
    )
    encrypted_chat_cnt = 0
    if active_conv_ids:
        encrypted_chat_cnt = int(
            db.execute(
                select(func.count(HealthMessage.id)).where(
                    HealthMessage.conversation_id.in_(active_conv_ids),
                    HealthMessage.patient_id == patient_profile.id,
                )
            ).scalar()
            or 0
        )

    audit_rows = list(
        db.execute(select(AuditLog).order_by(AuditLog.timestamp.desc())).scalars().all()
    )
    consent_access_cnt = sum(
        1 for a in audit_rows if a.action in {"report_consent_accessed", "report_consent_downloaded"}
    )
    denied_cnt = sum(1 for a in audit_rows if a.outcome == "denied")
    login_events = [a for a in audit_rows if a.action == "user_logged_in" and a.actor_user_id == current_user.id]
    last_login_at = login_events[0].timestamp if login_events else None

    return PrivacyDashboardResponse(
        patient_id=patient_profile.id,
        generated_at=now_utc,
        encryption_status=PrivacyEncryptionStatusDTO(
            algorithm="AES-256-GCM",
            active_encrypted_reports_count=len(active_reports),
            encrypted_extraction_blobs_count=extraction_blobs_count,
            encrypted_chat_messages_count=encrypted_chat_cnt,
            key_storage_policy="Environment variable master key (never stored in PostgreSQL)",
            at_rest_storage_isolated=True,
        ),
        rls_protection=PrivacyRlsStatusDTO(
            runtime_role=runtime_role,
            bypass_rls=bypass_rls,
            rls_enforced=bool(bypass_rls is False),
            transaction_local_isolation=True,
        ),
        storage_summary=PrivacyStorageSummaryDTO(
            total_active_reports=len(active_reports),
            soft_deleted_reports_count=len(deleted_reports),
            total_measurements=len(active_meas),
            confirmed_measurements_count=confirmed_cnt,
            unconfirmed_measurements_count=unconfirmed_cnt,
            verified_reports_count=verified_count,
            active_health_conversations_count=len(active_conv_ids),
        ),
        consent_summary=PrivacyConsentSummaryDTO(
            active_granted_consents_count=active_granted,
            revoked_or_expired_consents_count=inactive_granted,
            shared_with_me_active_count=active_shared,
            read_only_enforced=True,
        ),
        audit_summary=PrivacyAuditSummaryDTO(
            total_recorded_events=len(audit_rows),
            authorized_family_access_count=consent_access_cnt,
            denied_security_events_count=denied_cnt,
            last_login_at=last_login_at,
        ),
        retention_and_deletion_policy=PrivacyRetentionPolicyDTO(
            report_deletion_behavior=(
                "Deleting a report immediately purges encrypted report and OCR ciphertext files from private storage "
                "and marks the database report record soft-deleted."
            ),
            audit_log_retention_note=(
                "Non-sensitive security audit events (action, resource type/ID, outcome, timestamp) are retained "
                "for accountability; clinical contents, passwords, JWTs, and encryption keys are never logged."
            ),
            limitations=[
                "Soft-deleted report metadata rows and derived measurements remain linked with RESTRICT foreign keys unless purged administratively.",
                "Because a single prototype AES-256-GCM key encrypts stored blobs, deleting blobs removes decryptable ciphertext permanently.",
                "Audit logs persist across report deletion to preserve security and access accountability.",
            ],
        ),
    )
