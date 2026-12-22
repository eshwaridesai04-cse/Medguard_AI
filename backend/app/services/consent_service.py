from datetime import datetime, timedelta, timezone
from typing import Optional
import uuid

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.connection import set_rls_user_context
from app.models.consent import ConsentRecord, FamilyAccess
from app.models.patient_profile import PatientProfile
from app.models.report import Report
from app.models.user import User
from app.schemas.consent import ConsentGrantRequest


def _ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def is_consent_active(consent: ConsentRecord, now: Optional[datetime] = None) -> bool:
    check_time = now or datetime.now(timezone.utc)
    if consent.revoked_at is not None:
        return False
    if consent.expires_at is not None and _ensure_utc(consent.expires_at) <= check_time:
        return False
    return True


def grant_family_consent(
    db: Session,
    *,
    current_user: User,
    patient_profile: PatientProfile,
    payload: ConsentGrantRequest,
) -> ConsentRecord:
    """Grant scoped, time-bound consent to another registered user (self-grants forbidden)."""
    set_rls_user_context(db, current_user.id)

    target_user = db.execute(
        select(User).where(User.email == payload.authorized_user_email)
    ).scalar_one_or_none()
    if target_user is None or target_user.account_status != "active":
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Authorized user account not found.",
        )

    if target_user.id == current_user.id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="A patient cannot grant consent to themselves.",
        )

    if payload.target_report_id is not None:
        owned_report = db.execute(
            select(Report).where(
                Report.id == payload.target_report_id,
                Report.patient_id == patient_profile.id,
                Report.deleted_at.is_(None),
            )
        ).scalar_one_or_none()
        if owned_report is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Target report not found under your patient profile.",
            )

    expires_at = payload.expires_at
    now_utc = datetime.now(timezone.utc)
    if expires_at is not None:
        if _ensure_utc(expires_at) <= now_utc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Consent expiration timestamp must be in the future.",
            )
    elif payload.expires_in_hours is not None:
        expires_at = now_utc + timedelta(hours=payload.expires_in_hours)

    consent = ConsentRecord(
        patient_id=patient_profile.id,
        authorized_user_id=target_user.id,
        purpose=payload.purpose,
        access_scope=payload.access_scope,
        permitted_actions=payload.permitted_actions,
        relationship_label=payload.relationship_label.strip() if payload.relationship_label else None,
        target_report_id=payload.target_report_id,
        expires_at=expires_at,
        revoked_at=None,
    )
    db.add(consent)
    db.flush()

    family_access = FamilyAccess(
        patient_id=patient_profile.id,
        family_user_id=target_user.id,
        consent_id=consent.id,
        access_status="active",
    )
    db.add(family_access)
    db.commit()
    set_rls_user_context(db, current_user.id)
    db.refresh(consent)
    return consent


def list_user_consents(
    db: Session,
    *,
    current_user: User,
    patient_profile: Optional[PatientProfile],
) -> tuple[list[ConsentRecord], list[ConsentRecord]]:
    set_rls_user_context(db, current_user.id)
    granted_by_me: list[ConsentRecord] = []
    if patient_profile is not None:
        granted_by_me = list(
            db.execute(
                select(ConsentRecord)
                .where(ConsentRecord.patient_id == patient_profile.id)
                .order_by(ConsentRecord.granted_at.desc())
            )
            .scalars()
            .all()
        )

    shared_with_me = list(
        db.execute(
            select(ConsentRecord)
            .where(ConsentRecord.authorized_user_id == current_user.id)
            .order_by(ConsentRecord.granted_at.desc())
        )
        .scalars()
        .all()
    )
    return granted_by_me, shared_with_me


def get_authorized_consent_record(
    db: Session,
    *,
    current_user: User,
    own_profile: Optional[PatientProfile],
    consent_id: uuid.UUID,
) -> Optional[ConsentRecord]:
    """
    Fetch a consent record ONLY if the caller is the granting patient or the
    authorized family recipient (enforced by PostgreSQL RLS + app checks).
    """
    set_rls_user_context(db, current_user.id)
    consent = db.execute(
        select(ConsentRecord).where(ConsentRecord.id == consent_id)
    ).scalar_one_or_none()
    if consent is None:
        return None
    is_grantor = own_profile is not None and consent.patient_id == own_profile.id
    is_recipient = consent.authorized_user_id == current_user.id
    if not (is_grantor or is_recipient):
        return None
    return consent


def revoke_family_consent(
    db: Session,
    *,
    current_user: User,
    patient_profile: PatientProfile,
    consent_id: uuid.UUID,
) -> ConsentRecord:
    set_rls_user_context(db, current_user.id)
    consent = db.execute(
        select(ConsentRecord).where(ConsentRecord.id == consent_id)
    ).scalar_one_or_none()
    if consent is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied or consent record not found.",
        )
    if consent.patient_id != patient_profile.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only the owning patient can revoke a consent grant.",
        )

    now = datetime.now(timezone.utc)
    if consent.revoked_at is None:
        consent.revoked_at = now

    family_access = db.execute(
        select(FamilyAccess).where(FamilyAccess.consent_id == consent.id)
    ).scalar_one_or_none()
    if family_access is not None:
        family_access.access_status = "revoked"

    db.commit()
    set_rls_user_context(db, current_user.id)
    db.refresh(consent)
    return consent
