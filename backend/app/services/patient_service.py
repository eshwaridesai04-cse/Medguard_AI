from typing import Optional
import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.connection import set_rls_user_context
from app.models.measurement import Measurement
from app.models.patient_profile import PatientProfile
from app.models.report import Report
from app.models.user import User
from app.schemas.patient import AuthProfileUpdateRequest, PatientProfileUpsertRequest


def upsert_patient_profile(
    db: Session,
    *,
    current_user: User,
    payload: PatientProfileUpsertRequest,
) -> tuple[PatientProfile, bool]:
    """
    Create or update the authenticated user's own PatientProfile.
    Returns (profile, created_flag).
    """
    set_rls_user_context(db, current_user.id)
    stmt = select(PatientProfile).where(PatientProfile.user_id == current_user.id)
    existing = db.execute(stmt).scalar_one_or_none()
    if existing is None:
        profile = PatientProfile(
            user_id=current_user.id,
            full_name=payload.full_name or "",
            date_of_birth=payload.date_of_birth,
            gender=payload.gender,
            preferred_language=payload.preferred_language,
        )
        db.add(profile)
        db.commit()
        set_rls_user_context(db, current_user.id)
        db.refresh(profile)
        return profile, True

    if payload.full_name is not None:
        existing.full_name = payload.full_name
    if payload.date_of_birth is not None:
        existing.date_of_birth = payload.date_of_birth
    if payload.gender is not None:
        existing.gender = payload.gender
    existing.preferred_language = payload.preferred_language
    db.commit()
    set_rls_user_context(db, current_user.id)
    db.refresh(existing)
    return existing, False


def update_owned_patient_profile(
    db: Session,
    *,
    profile: PatientProfile,
    payload: AuthProfileUpdateRequest,
) -> PatientProfile:
    """Update only permitted fields on the authenticated patient's own profile."""
    set_rls_user_context(db, profile.user_id)
    if payload.full_name is not None:
        profile.full_name = payload.full_name
    if payload.date_of_birth is not None:
        profile.date_of_birth = payload.date_of_birth
    if payload.gender is not None:
        profile.gender = payload.gender
    if payload.preferred_language is not None:
        profile.preferred_language = payload.preferred_language
    db.commit()
    set_rls_user_context(db, profile.user_id)
    db.refresh(profile)
    return profile


def list_owned_reports(db: Session, *, patient_id: uuid.UUID) -> list[Report]:
    """Return non-deleted medical report metadata owned strictly by patient_id."""
    stmt = (
        select(Report)
        .where(Report.patient_id == patient_id, Report.deleted_at.is_(None))
        .order_by(Report.uploaded_at.desc())
    )
    return list(db.execute(stmt).scalars().all())


def list_owned_measurements(
    db: Session,
    *,
    patient_id: uuid.UUID,
    test_name: Optional[str] = None,
) -> list[Measurement]:
    """Return structured clinical measurements owned strictly by patient_id."""
    stmt = select(Measurement).where(Measurement.patient_id == patient_id)
    if test_name:
        stmt = stmt.where(Measurement.test_name == test_name.strip())
    stmt = stmt.order_by(Measurement.measured_at.asc(), Measurement.created_at.asc())
    return list(db.execute(stmt).scalars().all())


def build_owned_health_history(db: Session, *, patient_id: uuid.UUID) -> dict:
    """
    Build the authenticated patient's longitudinal health history from actual DB rows
    (no hardcoded statistics or synthetic defaults).
    """
    reports = list_owned_reports(db, patient_id=patient_id)
    measurements = list_owned_measurements(db, patient_id=patient_id)

    grouped: dict[str, list[Measurement]] = {}
    for m in measurements:
        grouped.setdefault(m.test_name, []).append(m)

    series = []
    for t_name, items in grouped.items():
        series.append(
            {
                "test_name": t_name,
                "unit": items[-1].unit,
                "readings_count": len(items),
                "measurements": items,
            }
        )

    return {
        "patient_id": patient_id,
        "reports_count": len(reports),
        "measurements_count": len(measurements),
        "reports": reports,
        "series": series,
    }
