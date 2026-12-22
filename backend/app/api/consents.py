import uuid

from fastapi import APIRouter, Depends, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import get_current_patient_profile, get_current_user
from app.database.connection import get_db, set_rls_user_context
from app.models.patient_profile import PatientProfile
from app.models.user import User
from app.schemas.consent import (
    ConsentGrantRequest,
    ConsentListResponse,
    ConsentRecordResponse,
    ConsentRevokeResponse,
)
from app.services.audit_service import record_audit_log
from app.services.consent_service import (
    grant_family_consent,
    is_consent_active,
    list_user_consents,
    revoke_family_consent,
)

router = APIRouter(prefix="/api/consents", tags=["Patient Consent & Family Access"])


@router.post("/", response_model=ConsentRecordResponse, status_code=status.HTTP_201_CREATED)
def create_consent(
    payload: ConsentGrantRequest,
    current_user: User = Depends(get_current_user),
    patient_profile: PatientProfile = Depends(get_current_patient_profile),
    db: Session = Depends(get_db),
) -> ConsentRecordResponse:
    """Grant scoped, revocable, time-bound consent to an authorized family member/user."""
    consent = grant_family_consent(
        db,
        current_user=current_user,
        patient_profile=patient_profile,
        payload=payload,
    )
    record_audit_log(
        db,
        actor_user_id=current_user.id,
        action="consent_granted",
        resource_type="consent_records",
        resource_id=consent.id,
        outcome="success",
    )
    dto = ConsentRecordResponse.model_validate(consent)
    dto.is_active = is_consent_active(consent)
    return dto


@router.get("/", response_model=ConsentListResponse)
def list_consents(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ConsentListResponse:
    """List consents granted by the patient and consents shared with the current user."""
    set_rls_user_context(db, current_user.id)
    own_profile = db.execute(
        select(PatientProfile).where(PatientProfile.user_id == current_user.id)
    ).scalar_one_or_none()
    granted, shared = list_user_consents(
        db, current_user=current_user, patient_profile=own_profile
    )

    granted_dtos = []
    for c in granted:
        dto = ConsentRecordResponse.model_validate(c)
        dto.is_active = is_consent_active(c)
        granted_dtos.append(dto)

    shared_dtos = []
    for c in shared:
        dto = ConsentRecordResponse.model_validate(c)
        dto.is_active = is_consent_active(c)
        shared_dtos.append(dto)

    return ConsentListResponse(granted_by_me=granted_dtos, shared_with_me=shared_dtos)


@router.post("/{consent_id}/revoke", response_model=ConsentRevokeResponse)
def revoke_consent(
    consent_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    patient_profile: PatientProfile = Depends(get_current_patient_profile),
    db: Session = Depends(get_db),
) -> ConsentRevokeResponse:
    """Immediately revoke an active consent record and disable family access."""
    consent = revoke_family_consent(
        db,
        current_user=current_user,
        patient_profile=patient_profile,
        consent_id=consent_id,
    )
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
