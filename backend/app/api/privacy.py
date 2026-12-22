import uuid
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.core.security import get_current_patient_profile, get_current_user
from app.database.connection import get_db, set_rls_user_context
from app.models.patient_profile import PatientProfile
from app.models.user import User
from app.schemas.consent import ConsentGrantRequest, ConsentRevokeResponse
from app.schemas.patient import MeasurementResponse
from app.schemas.privacy import (
    PrivacyAccessHistoryResponse,
    PrivacyConsentDetailDTO,
    PrivacyConsentListResponse,
    PrivacyDashboardResponse,
    PrivacySecurityEventsResponse,
)
from app.schemas.report import ReportDeleteResponse, ReportSecureResponse
from app.services.audit_service import record_audit_log
from app.services.consent_service import (
    get_authorized_consent_record,
    grant_family_consent,
    revoke_family_consent,
)
from app.services.patient_service import list_owned_measurements, list_owned_reports
from app.services.privacy_service import (
    build_privacy_dashboard,
    fetch_privacy_access_history,
    fetch_privacy_security_events,
    get_privacy_consent_detail,
    list_privacy_consents,
)
from app.services.report_service import get_authorized_report, soft_delete_owned_report

router = APIRouter(prefix="/api/privacy", tags=["Privacy Dashboard & Consent Management"])


@router.get("/dashboard", response_model=PrivacyDashboardResponse)
def get_privacy_dashboard(
    current_user: User = Depends(get_current_user),
    patient_profile: PatientProfile = Depends(get_current_patient_profile),
    db: Session = Depends(get_db),
) -> PrivacyDashboardResponse:
    """Return live PostgreSQL-backed encryption, RLS, storage, consent, and audit summaries."""
    dash = build_privacy_dashboard(
        db, current_user=current_user, patient_profile=patient_profile
    )
    record_audit_log(
        db,
        actor_user_id=current_user.id,
        action="privacy_dashboard_viewed",
        resource_type="patient_profiles",
        resource_id=patient_profile.id,
        outcome="success",
    )
    return dash


@router.get("/access-history", response_model=PrivacyAccessHistoryResponse)
def get_privacy_access_history(
    limit: int = Query(default=50, ge=1, le=200),
    only_external: bool = Query(default=False),
    current_user: User = Depends(get_current_user),
    patient_profile: PatientProfile = Depends(get_current_patient_profile),
    db: Session = Depends(get_db),
) -> PrivacyAccessHistoryResponse:
    """List chronological audit log events for this patient's records under PostgreSQL RLS."""
    return fetch_privacy_access_history(
        db,
        current_user=current_user,
        patient_profile=patient_profile,
        limit=limit,
        only_external=only_external,
    )


@router.get("/active-consents", response_model=PrivacyConsentListResponse)
def get_active_consents(
    current_user: User = Depends(get_current_user),
    patient_profile: PatientProfile = Depends(get_current_patient_profile),
    db: Session = Depends(get_db),
) -> PrivacyConsentListResponse:
    """List strictly active (non-revoked, non-expired) consents granted by or shared with current user."""
    return list_privacy_consents(
        db,
        current_user=current_user,
        patient_profile=patient_profile,
        active_only=True,
    )


@router.get("/security-events", response_model=PrivacySecurityEventsResponse)
def get_security_events(
    limit: int = Query(default=50, ge=1, le=200),
    current_user: User = Depends(get_current_user),
    patient_profile: PatientProfile = Depends(get_current_patient_profile),
    db: Session = Depends(get_db),
) -> PrivacySecurityEventsResponse:
    """Return security-relevant audit events (auth, consent updates, deletions, denied requests)."""
    return fetch_privacy_security_events(
        db,
        current_user=current_user,
        patient_profile=patient_profile,
        limit=limit,
    )


@router.post("/consents", response_model=PrivacyConsentDetailDTO, status_code=status.HTTP_201_CREATED)
def create_privacy_consent(
    payload: ConsentGrantRequest,
    current_user: User = Depends(get_current_user),
    patient_profile: PatientProfile = Depends(get_current_patient_profile),
    db: Session = Depends(get_db),
) -> PrivacyConsentDetailDTO:
    """Explicitly grant scoped, read-only, expiring, and revocable consent to another user."""
    try:
        consent = grant_family_consent(
            db,
            current_user=current_user,
            patient_profile=patient_profile,
            payload=payload,
        )
    except HTTPException as exc:
        record_audit_log(
            db,
            actor_user_id=current_user.id,
            action="consent_grant_rejected",
            resource_type="consent_records",
            resource_id=patient_profile.id,
            outcome="denied",
        )
        raise exc

    record_audit_log(
        db,
        actor_user_id=current_user.id,
        action="consent_granted",
        resource_type="consent_records",
        resource_id=consent.id,
        outcome="success",
    )
    set_rls_user_context(db, current_user.id)
    return get_privacy_consent_detail(db, consent)


@router.get("/consents", response_model=PrivacyConsentListResponse)
def list_all_privacy_consents(
    current_user: User = Depends(get_current_user),
    patient_profile: PatientProfile = Depends(get_current_patient_profile),
    db: Session = Depends(get_db),
) -> PrivacyConsentListResponse:
    """List full consent history (active, revoked, expired) granted by or shared with current user."""
    return list_privacy_consents(
        db,
        current_user=current_user,
        patient_profile=patient_profile,
        active_only=False,
    )


@router.get("/consents/{consent_id}", response_model=PrivacyConsentDetailDTO)
def get_single_privacy_consent(
    consent_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    patient_profile: PatientProfile = Depends(get_current_patient_profile),
    db: Session = Depends(get_db),
) -> PrivacyConsentDetailDTO:
    """Inspect a single consent record if current user is grantor or authorized recipient."""
    consent = get_authorized_consent_record(
        db,
        current_user=current_user,
        own_profile=patient_profile,
        consent_id=consent_id,
    )
    if consent is None:
        record_audit_log(
            db,
            actor_user_id=current_user.id,
            action="consent_view_denied",
            resource_type="consent_records",
            resource_id=consent_id,
            outcome="denied",
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied: you are not authorized to view this consent record.",
        )
    return get_privacy_consent_detail(db, consent)


@router.post("/consents/{consent_id}/revoke", response_model=ConsentRevokeResponse)
def revoke_privacy_consent(
    consent_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    patient_profile: PatientProfile = Depends(get_current_patient_profile),
    db: Session = Depends(get_db),
) -> ConsentRevokeResponse:
    """Immediately revoke an owned consent grant and disable family access."""
    try:
        consent = revoke_family_consent(
            db,
            current_user=current_user,
            patient_profile=patient_profile,
            consent_id=consent_id,
        )
    except HTTPException as exc:
        record_audit_log(
            db,
            actor_user_id=current_user.id,
            action="consent_revoke_denied",
            resource_type="consent_records",
            resource_id=consent_id,
            outcome="denied",
        )
        raise exc

    record_audit_log(
        db,
        actor_user_id=current_user.id,
        action="consent_revoked",
        resource_type="consent_records",
        resource_id=consent.id,
        outcome="success",
    )
    return ConsentRevokeResponse(
        revoked=True,
        consent_id=consent.id,
        revoked_at=consent.revoked_at,
    )


@router.get("/reports", response_model=list[ReportSecureResponse])
def manage_owned_reports(
    current_user: User = Depends(get_current_user),
    patient_profile: PatientProfile = Depends(get_current_patient_profile),
    db: Session = Depends(get_db),
) -> list[ReportSecureResponse]:
    """Patient-controlled view of active stored encrypted reports."""
    set_rls_user_context(db, current_user.id)
    reports = list_owned_reports(db, patient_id=patient_profile.id)
    return [ReportSecureResponse.model_validate(r) for r in reports]


@router.get("/measurements", response_model=list[MeasurementResponse])
def manage_owned_measurements(
    report_id: Optional[uuid.UUID] = Query(default=None),
    current_user: User = Depends(get_current_user),
    patient_profile: PatientProfile = Depends(get_current_patient_profile),
    db: Session = Depends(get_db),
) -> list[MeasurementResponse]:
    """Patient-controlled view of active stored measurements (optionally scoped to a single report)."""
    set_rls_user_context(db, current_user.id)
    active_report_ids = {r.id for r in list_owned_reports(db, patient_id=patient_profile.id)}
    rows = [
        m
        for m in list_owned_measurements(db, patient_id=patient_profile.id)
        if m.report_id in active_report_ids
    ]
    if report_id is not None:
        rows = [m for m in rows if m.report_id == report_id]
    return [MeasurementResponse.model_validate(m) for m in rows]


@router.delete("/reports/{report_id}", response_model=ReportDeleteResponse)
def privacy_delete_owned_report(
    report_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    patient_profile: PatientProfile = Depends(get_current_patient_profile),
    db: Session = Depends(get_db),
) -> ReportDeleteResponse:
    """
    Patient-controlled report deletion: safely purges encrypted files, soft-deletes
    report metadata, preserves non-sensitive audit logs, and blocks cross-patient deletion.
    """
    report, access_type = get_authorized_report(
        db,
        current_user=current_user,
        own_profile=patient_profile,
        report_id=report_id,
        require_owner=True,
    )
    if report is None:
        if access_type == "deleted":
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Report not found.")
        record_audit_log(
            db,
            actor_user_id=current_user.id,
            action="report_delete_denied",
            resource_type="reports",
            resource_id=report_id,
            outcome="denied",
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied: only the owning patient can delete this report.",
        )

    soft_delete_owned_report(db, current_user=current_user, report=report)
    record_audit_log(
        db,
        actor_user_id=current_user.id,
        action="report_deleted",
        resource_type="reports",
        resource_id=report_id,
        outcome="success",
    )
    return ReportDeleteResponse(
        deleted=True,
        report_id=report_id,
        detail="Report deleted and encrypted payload removed; security audit trail preserved.",
    )
