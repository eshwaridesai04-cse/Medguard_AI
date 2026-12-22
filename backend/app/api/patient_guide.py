import uuid
from dataclasses import asdict
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai.patient_friendly_guide import (
    build_patient_friendly_guide,
    load_patient_friendly_kb,
)
from app.core.security import get_current_user
from app.database.connection import get_db, set_rls_user_context
from app.models.measurement import Measurement
from app.models.patient_profile import PatientProfile
from app.models.user import User
from app.services.audit_service import record_audit_log
from app.services.report_service import get_authorized_report

router = APIRouter(prefix="/api/patient-guide", tags=["Patient-Friendly 8-Section Guide"])


class ManualTestValueInput(BaseModel):
    test_name: str = Field(..., min_length=1, max_length=120)
    value: Optional[float] = None
    value_text: Optional[str] = Field(default=None, max_length=64)
    unit: Optional[str] = Field(default=None, max_length=32)
    reference_min: Optional[float] = None
    reference_max: Optional[float] = None
    reference_range_text: Optional[str] = Field(default=None, max_length=64)


class ManualGuideRequest(BaseModel):
    condition: Optional[str] = Field(default=None, max_length=120)
    symptoms: list[str] = Field(default_factory=list)
    tests: list[ManualTestValueInput] = Field(default_factory=list)


def _get_optional_profile(db: Session, user: User) -> Optional[PatientProfile]:
    set_rls_user_context(db, user.id)
    return db.execute(
        select(PatientProfile).where(PatientProfile.user_id == user.id)
    ).scalar_one_or_none()


@router.get("/conditions")
def list_supported_conditions(current_user: User = Depends(get_current_user)) -> dict:
    """List curated medical conditions supported by the 8-section patient-friendly guide."""
    kb = load_patient_friendly_kb()
    return {
        "knowledge_base_version": kb["kb_version"],
        "sources": kb.get("sources", []),
        "conditions": [
            {
                "key": key,
                "label": val["label"],
                "body_system": val["body_system"],
                "illustration_key": val["illustration_key"],
            }
            for key, val in kb["conditions"].items()
        ],
    }


@router.post("/analyze-values")
def analyze_manual_values(
    payload: ManualGuideRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    """Generate the 8-section patient-friendly guide from manually entered lab values."""
    if not payload.tests and not (payload.condition and payload.condition.strip()):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="Please enter at least one medical test value or choose a condition.",
        )

    result = build_patient_friendly_guide(
        test_items=[t.model_dump() for t in payload.tests],
        reported_condition=payload.condition,
        reported_symptoms=payload.symptoms,
    )
    record_audit_log(
        db,
        actor_user_id=current_user.id,
        action="patient_guide_manual_generated",
        resource_type="patient_guide",
        resource_id=None,
        outcome="success",
    )
    return asdict(result)


@router.get("/report/{report_id}")
def get_patient_guide_for_report(
    report_id: uuid.UUID,
    condition: Optional[str] = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    """
    Generate the 8-section patient-friendly guide for an authorized uploaded report
    using its actual extracted measurements and printed laboratory reference ranges.
    """
    own_profile = _get_optional_profile(db, current_user)
    report, access_type = get_authorized_report(
        db,
        current_user=current_user,
        own_profile=own_profile,
        report_id=report_id,
    )
    if report is None:
        if access_type == "deleted":
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Report not found.")
        record_audit_log(
            db,
            actor_user_id=current_user.id,
            action="patient_guide_view_denied",
            resource_type="reports",
            resource_id=report_id,
            outcome="denied",
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied: you are not authorized to view this report's guide.",
        )

    set_rls_user_context(db, current_user.id)
    meas_rows = list(
        db.execute(
            select(Measurement)
            .where(Measurement.report_id == report.id, Measurement.patient_id == report.patient_id)
            .order_by(Measurement.page_number.asc(), Measurement.created_at.asc())
        )
        .scalars()
        .all()
    )

    test_items = [
        {
            "test_name": m.test_name,
            "value": float(m.numerical_value) if m.numerical_value is not None else None,
            "value_text": m.original_value_text,
            "unit": m.unit,
            "reference_min": float(m.reference_min) if m.reference_min is not None else None,
            "reference_max": float(m.reference_max) if m.reference_max is not None else None,
            "reference_range_text": m.reference_range_text,
        }
        for m in meas_rows
    ]

    result = build_patient_friendly_guide(
        test_items=test_items,
        reported_condition=condition,
    )
    record_audit_log(
        db,
        actor_user_id=current_user.id,
        action="patient_guide_report_viewed",
        resource_type="reports",
        resource_id=report.id,
        outcome="success",
    )
    return asdict(result)
