import logging
import uuid
from datetime import datetime, timezone
from typing import Optional

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.connection import set_rls_user_context
from app.models.consent import ConsentRecord, FamilyAccess
from app.models.patient_profile import PatientProfile
from app.models.report import Report, ReportExtraction
from app.models.user import User
from app.services.encryption_service import (
    DecryptionIntegrityError,
    EncryptionConfigurationError,
    decrypt_stored_report,
    delete_stored_report_blob,
    encrypt_and_store_report,
)
from app.services.file_validation_service import ValidatedUpload

logger = logging.getLogger("medguard.reports")


def _ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _has_active_report_consent(
    db: Session,
    *,
    patient_id: uuid.UUID,
    user_id: uuid.UUID,
    report_id: uuid.UUID,
    required_scopes: set[str],
) -> bool:
    """Verify an active, unrevoked, unexpired ConsentRecord + FamilyAccess grant exists."""
    now = datetime.now(timezone.utc)
    stmt = (
        select(ConsentRecord)
        .join(FamilyAccess, FamilyAccess.consent_id == ConsentRecord.id)
        .where(
            ConsentRecord.patient_id == patient_id,
            ConsentRecord.authorized_user_id == user_id,
            FamilyAccess.patient_id == patient_id,
            FamilyAccess.family_user_id == user_id,
            FamilyAccess.access_status == "active",
            ConsentRecord.revoked_at.is_(None),
            ConsentRecord.access_scope.in_(required_scopes),
        )
    )
    grants = db.execute(stmt).scalars().all()
    for grant in grants:
        if grant.expires_at is not None and _ensure_utc(grant.expires_at) <= now:
            continue
        if grant.target_report_id is not None and grant.target_report_id != report_id:
            continue
        return True
    return False


def create_encrypted_report(
    db: Session,
    *,
    current_user: User,
    patient_profile: PatientProfile,
    validated: ValidatedUpload,
) -> Report:
    """Encrypt validated report bytes via AES-256-GCM and persist metadata under RLS."""
    report_id = uuid.uuid4()
    try:
        enc_meta = encrypt_and_store_report(
            validated.content,
            report_id=report_id,
            patient_id=patient_profile.id,
            file_checksum=validated.sha256_checksum,
        )
    except EncryptionConfigurationError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Report encryption service is not configured.",
        ) from exc

    logger.info(
        "Encryption completed (report_id=%s, algorithm=%s)",
        report_id,
        enc_meta.encryption_algorithm,
    )

    set_rls_user_context(db, current_user.id)
    report = Report(
        id=report_id,
        patient_id=patient_profile.id,
        original_filename=validated.sanitized_filename,
        storage_key=enc_meta.storage_key,
        file_checksum=validated.sha256_checksum,
        mime_type=validated.canonical_mime_type,
        file_size=validated.file_size,
        encryption_algorithm=enc_meta.encryption_algorithm,
        encryption_nonce=enc_meta.encryption_nonce,
        encryption_tag=enc_meta.encryption_tag,
        processing_status="uploaded",
        verification_status="pending_verification",
    )
    try:
        db.add(report)
        db.commit()
        set_rls_user_context(db, current_user.id)
        db.refresh(report)
        logger.info("Metadata saved (report_id=%s, status=%s)", report.id, report.processing_status)
        return report
    except Exception:
        db.rollback()
        delete_stored_report_blob(enc_meta.storage_key)
        raise


def list_accessible_reports(
    db: Session,
    *,
    current_user: User,
    own_profile: Optional[PatientProfile],
) -> tuple[list[Report], list[Report]]:
    """
    Return (owned_reports, shared_reports) enforced by both PostgreSQL RLS
    and explicit application-level consent validation.
    """
    set_rls_user_context(db, current_user.id)
    owned: list[Report] = []
    if own_profile is not None:
        owned = list(
            db.execute(
                select(Report)
                .where(Report.patient_id == own_profile.id, Report.deleted_at.is_(None))
                .order_by(Report.uploaded_at.desc())
            )
            .scalars()
            .all()
        )

    all_visible = list(
        db.execute(
            select(Report)
            .where(Report.deleted_at.is_(None))
            .order_by(Report.uploaded_at.desc())
        )
        .scalars()
        .all()
    )

    owned_ids = {r.id for r in owned}
    shared: list[Report] = []
    for rep in all_visible:
        if rep.id in owned_ids:
            continue
        if _has_active_report_consent(
            db,
            patient_id=rep.patient_id,
            user_id=current_user.id,
            report_id=rep.id,
            required_scopes={"full", "read_reports"},
        ):
            shared.append(rep)

    return owned, shared


def get_authorized_report(
    db: Session,
    *,
    current_user: User,
    own_profile: Optional[PatientProfile],
    report_id: uuid.UUID,
    require_owner: bool = False,
) -> tuple[Optional[Report], str]:
    """
    Look up a report under RLS and check ownership or active report consent.
    Returns (report, access_type) or (None, 'denied') without leaking cross-patient existence.
    """
    set_rls_user_context(db, current_user.id)
    report = db.execute(select(Report).where(Report.id == report_id)).scalar_one_or_none()
    if report is None:
        return None, "denied"

    if report.deleted_at is not None:
        return None, "deleted"

    if own_profile is not None and report.patient_id == own_profile.id:
        return report, "owner"

    if require_owner:
        return None, "forbidden_not_owner"

    if _has_active_report_consent(
        db,
        patient_id=report.patient_id,
        user_id=current_user.id,
        report_id=report.id,
        required_scopes={"full", "read_reports"},
    ):
        return report, "shared_consent"

    return None, "denied"


def decrypt_report_for_authorized_user(report: Report) -> bytes:
    """Decrypt a report blob from private storage and verify GCM tag + SHA-256 checksum."""
    try:
        return decrypt_stored_report(
            storage_key=report.storage_key,
            encryption_nonce=report.encryption_nonce,
            encryption_tag=report.encryption_tag,
            report_id=report.id,
            patient_id=report.patient_id,
            expected_checksum=report.file_checksum,
        )
    except EncryptionConfigurationError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Report decryption service is not configured.",
        ) from exc
    except DecryptionIntegrityError as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Report integrity check failed during decryption.",
        ) from exc


def soft_delete_owned_report(
    db: Session,
    *,
    current_user: User,
    report: Report,
) -> None:
    """Soft-delete an owned report in PostgreSQL and remove encrypted report & extraction blobs."""
    set_rls_user_context(db, current_user.id)
    storage_key = report.storage_key
    extraction_keys = [
        k
        for k in db.execute(
            select(ReportExtraction.extracted_text_storage_key).where(
                ReportExtraction.report_id == report.id
            )
        )
        .scalars()
        .all()
        if not k.startswith("failed_")
    ]
    report.deleted_at = datetime.now(timezone.utc)
    report.processing_status = "deleted"
    db.commit()
    delete_stored_report_blob(storage_key)
    for ext_key in extraction_keys:
        delete_stored_report_blob(ext_key)
