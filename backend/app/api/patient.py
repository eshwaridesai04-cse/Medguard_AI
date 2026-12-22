from typing import Optional

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.orm import Session

from app.core.security import get_current_patient_profile, get_current_user
from app.database.connection import get_db
from app.models.patient_profile import PatientProfile
from app.models.user import User
from app.schemas.patient import (
    HealthHistoryResponse,
    MeasurementResponse,
    PatientProfileResponse,
    PatientProfileUpsertRequest,
    ReportMetadataResponse,
)
from app.services.audit_service import record_audit_log
from app.services.patient_service import (
    build_owned_health_history,
    list_owned_measurements,
    list_owned_reports,
    upsert_patient_profile,
)

router = APIRouter(prefix="/api/patient", tags=["Patient Data (Authenticated & Owned)"])


@router.post("/profile", response_model=PatientProfileResponse)
def create_or_update_profile(
    payload: PatientProfileUpsertRequest,
    response: Response,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> PatientProfileResponse:
    """
    Create or update the authenticated user's own patient profile.
    User identity is derived strictly from the verified JWT.
    """
    profile, created = upsert_patient_profile(db, current_user=current_user, payload=payload)
    response.status_code = status.HTTP_201_CREATED if created else status.HTTP_200_OK

    record_audit_log(
        db,
        actor_user_id=current_user.id,
        action="patient_profile_created" if created else "patient_profile_updated",
        resource_type="patient_profiles",
        resource_id=profile.id,
        outcome="success",
    )
    return PatientProfileResponse.model_validate(profile)


@router.get("/profile", response_model=PatientProfileResponse)
def get_my_profile(
    profile: PatientProfile = Depends(get_current_patient_profile),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> PatientProfileResponse:
    """Retrieve the authenticated user's own patient profile."""
    record_audit_log(
        db,
        actor_user_id=current_user.id,
        action="patient_profile_viewed",
        resource_type="patient_profiles",
        resource_id=profile.id,
        outcome="success",
    )
    return PatientProfileResponse.model_validate(profile)


@router.get("/reports", response_model=list[ReportMetadataResponse])
def get_my_reports(
    profile: PatientProfile = Depends(get_current_patient_profile),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[ReportMetadataResponse]:
    """List non-deleted medical report metadata owned by the authenticated patient."""
    reports = list_owned_reports(db, patient_id=profile.id)
    record_audit_log(
        db,
        actor_user_id=current_user.id,
        action="patient_reports_listed",
        resource_type="reports",
        resource_id=profile.id,
        outcome="success",
    )
    return [ReportMetadataResponse.model_validate(r) for r in reports]


@router.get("/measurements", response_model=list[MeasurementResponse])
def get_my_measurements(
    test_name: Optional[str] = Query(default=None, max_length=255),
    profile: PatientProfile = Depends(get_current_patient_profile),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[MeasurementResponse]:
    """List clinical measurements owned strictly by the authenticated patient."""
    measurements = list_owned_measurements(db, patient_id=profile.id, test_name=test_name)
    record_audit_log(
        db,
        actor_user_id=current_user.id,
        action="patient_measurements_listed",
        resource_type="measurements",
        resource_id=profile.id,
        outcome="success",
    )
    return [MeasurementResponse.model_validate(m) for m in measurements]


@router.get("/health-history", response_model=HealthHistoryResponse)
def get_my_health_history(
    profile: PatientProfile = Depends(get_current_patient_profile),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> HealthHistoryResponse:
    """Return longitudinal health history grouped by test_name for the authenticated patient."""
    history = build_owned_health_history(db, patient_id=profile.id)
    record_audit_log(
        db,
        actor_user_id=current_user.id,
        action="patient_health_history_viewed",
        resource_type="patient_profiles",
        resource_id=profile.id,
        outcome="success",
    )
    return HealthHistoryResponse(
        patient_id=history["patient_id"],
        reports_count=history["reports_count"],
        measurements_count=history["measurements_count"],
        reports=[ReportMetadataResponse.model_validate(r) for r in history["reports"]],
        series=[
            {
                "test_name": s["test_name"],
                "unit": s["unit"],
                "readings_count": s["readings_count"],
                "measurements": [MeasurementResponse.model_validate(m) for m in s["measurements"]],
            }
            for s in history["series"]
        ],
    )
