import uuid
from typing import Optional

from fastapi import APIRouter, Body, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import get_current_patient_profile, get_current_user
from app.database.connection import get_db, set_rls_user_context
from app.models.patient_profile import PatientProfile
from app.models.user import User
from app.schemas.verification import (
    ManualReviewRequest,
    VerificationEvidenceResponse,
    VerificationResultResponse,
    VerifyReportRequest,
)
from app.services.audit_service import record_audit_log
from app.services.report_service import get_authorized_report
from app.services.verification_service import (
    get_authorized_verification_result,
    submit_manual_verification_review,
    verify_owned_report,
)

router = APIRouter(prefix="/api/reports", tags=["Report Verification"])


def _get_optional_patient_profile(db: Session, user: User) -> PatientProfile | None:
    set_rls_user_context(db, user.id)
    return db.execute(
        select(PatientProfile).where(PatientProfile.user_id == user.id)
    ).scalar_one_or_none()


@router.post("/{report_id}/verify", response_model=VerificationResultResponse)
def verify_report(
    report_id: uuid.UUID,
    payload: Optional[VerifyReportRequest] = Body(default=None),
    current_user: User = Depends(get_current_user),
    patient_profile: PatientProfile = Depends(get_current_patient_profile),
    db: Session = Depends(get_db),
) -> VerificationResultResponse:
    """Run duplicate, consistency, integrity, and advisory ML verification on an owned report."""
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
            action="report_verify_denied",
            resource_type="reports",
            resource_id=report_id,
            outcome="denied",
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied: only the owning patient can verify this report.",
        )

    result = verify_owned_report(
        db,
        current_user=current_user,
        patient_profile=patient_profile,
        report=report,
        request_payload=payload,
    )
    record_audit_log(
        db,
        actor_user_id=current_user.id,
        action="report_verified",
        resource_type="verification_results",
        resource_id=result.id,
        outcome="success",
    )
    return VerificationResultResponse.model_validate(result)


@router.get("/{report_id}/verification", response_model=VerificationResultResponse)
def get_report_verification(
    report_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> VerificationResultResponse:
    """Retrieve verification status and summary for owner or consented user."""
    own_profile = _get_optional_patient_profile(db, current_user)
    ver = get_authorized_verification_result(
        db,
        current_user=current_user,
        own_profile=own_profile,
        report_id=report_id,
    )
    record_audit_log(
        db,
        actor_user_id=current_user.id,
        action="report_verification_viewed",
        resource_type="verification_results",
        resource_id=ver.id,
        outcome="success",
    )
    return VerificationResultResponse.model_validate(ver)


@router.get("/{report_id}/verification/evidence", response_model=list[VerificationEvidenceResponse])
def get_report_verification_evidence(
    report_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[VerificationEvidenceResponse]:
    """Retrieve detailed evidence findings for a report's verification."""
    own_profile = _get_optional_patient_profile(db, current_user)
    ver = get_authorized_verification_result(
        db,
        current_user=current_user,
        own_profile=own_profile,
        report_id=report_id,
    )
    return [VerificationEvidenceResponse.model_validate(e) for e in ver.evidence_items]


@router.post("/{report_id}/verification/manual-review", response_model=VerificationResultResponse)
def manual_review_report_verification(
    report_id: uuid.UUID,
    payload: ManualReviewRequest,
    current_user: User = Depends(get_current_user),
    patient_profile: PatientProfile = Depends(get_current_patient_profile),
    db: Session = Depends(get_db),
) -> VerificationResultResponse:
    """Record a manual review decision and notes for an owned report verification."""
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
            action="report_manual_review_denied",
            resource_type="reports",
            resource_id=report_id,
            outcome="denied",
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied: only the owning patient can submit manual review.",
        )

    ver = submit_manual_verification_review(
        db,
        current_user=current_user,
        patient_profile=patient_profile,
        report=report,
        payload=payload,
    )
    record_audit_log(
        db,
        actor_user_id=current_user.id,
        action="report_manual_review_submitted",
        resource_type="verification_results",
        resource_id=ver.id,
        outcome="success",
    )
    return VerificationResultResponse.model_validate(ver)
