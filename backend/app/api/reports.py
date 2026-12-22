import logging
import uuid

from fastapi import APIRouter, Depends, File, HTTPException, Response, UploadFile, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import get_current_patient_profile, get_current_user
from app.database.connection import get_db, set_rls_user_context
from app.models.patient_profile import PatientProfile
from app.models.user import User
from app.schemas.report import ReportDeleteResponse, ReportListResponse, ReportSecureResponse
from app.services.audit_service import record_audit_log
from app.services.file_validation_service import FileValidationError, validate_uploaded_report
from app.services.report_service import (
    create_encrypted_report,
    decrypt_report_for_authorized_user,
    get_authorized_report,
    list_accessible_reports,
    soft_delete_owned_report,
)

router = APIRouter(prefix="/api/reports", tags=["Medical Reports (Encrypted)"])
logger = logging.getLogger("medguard.reports")


def _get_optional_patient_profile(db: Session, user: User) -> PatientProfile | None:
    set_rls_user_context(db, user.id)
    return db.execute(
        select(PatientProfile).where(PatientProfile.user_id == user.id)
    ).scalar_one_or_none()


@router.post("/upload", response_model=ReportSecureResponse, status_code=status.HTTP_201_CREATED)
async def upload_medical_report(
    file: UploadFile = File(...),
    current_user: User = Depends(get_current_user),
    patient_profile: PatientProfile = Depends(get_current_patient_profile),
    db: Session = Depends(get_db),
) -> ReportSecureResponse:
    """
    Upload a medical report (PDF, JPG, JPEG, PNG; max 10 MB).
    Validates extension, MIME, file signature, size, and structure; encrypts with AES-256-GCM;
    stores outside public directories; and links strictly to the JWT-authenticated patient.
    """
    raw_bytes = await file.read()
    logger.info(
        "Upload received (patient_id=%s, size_bytes=%d)",
        patient_profile.id,
        len(raw_bytes),
    )
    try:
        validated = validate_uploaded_report(
            raw_filename=file.filename,
            declared_mime_type=file.content_type,
            content=raw_bytes,
        )
    except FileValidationError as exc:
        logger.warning(
            "Upload failed: file validation rejected (patient_id=%s, status=%d)",
            patient_profile.id,
            exc.status_code,
        )
        record_audit_log(
            db,
            actor_user_id=current_user.id,
            action="report_upload_rejected",
            resource_type="reports",
            resource_id=patient_profile.id,
            outcome="denied",
        )
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc

    logger.info(
        "File validation completed (patient_id=%s, mime_type=%s, sha256_prefix=%s)",
        patient_profile.id,
        validated.canonical_mime_type,
        validated.sha256_checksum[:12],
    )

    try:
        report = create_encrypted_report(
            db,
            current_user=current_user,
            patient_profile=patient_profile,
            validated=validated,
        )
    except Exception as exc:
        logger.error(
            "Upload failed during encryption or database persistence (patient_id=%s, error_type=%s)",
            patient_profile.id,
            type(exc).__name__,
        )
        raise

    record_audit_log(
        db,
        actor_user_id=current_user.id,
        action="report_uploaded",
        resource_type="reports",
        resource_id=report.id,
        outcome="success",
    )
    logger.info("Upload successful (report_id=%s, patient_id=%s)", report.id, patient_profile.id)
    item = ReportSecureResponse.model_validate(report)
    item.access_type = "owner"
    return item


@router.get("/", response_model=ReportListResponse)
def list_reports(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ReportListResponse:
    """List owned non-deleted reports and any reports shared via active consent."""
    own_profile = _get_optional_patient_profile(db, current_user)
    owned, shared = list_accessible_reports(db, current_user=current_user, own_profile=own_profile)

    owned_dtos = []
    for r in owned:
        dto = ReportSecureResponse.model_validate(r)
        dto.access_type = "owner"
        owned_dtos.append(dto)

    shared_dtos = []
    for r in shared:
        dto = ReportSecureResponse.model_validate(r)
        dto.access_type = "shared_consent"
        shared_dtos.append(dto)

    return ReportListResponse(reports=owned_dtos, shared_reports=shared_dtos)


@router.get("/{report_id}", response_model=ReportSecureResponse)
def get_report_metadata(
    report_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ReportSecureResponse:
    """Retrieve report metadata for the owning patient or an actively consented family member."""
    own_profile = _get_optional_patient_profile(db, current_user)
    report, access_type = get_authorized_report(
        db, current_user=current_user, own_profile=own_profile, report_id=report_id
    )
    if report is None:
        if access_type == "deleted":
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Report not found.")
        record_audit_log(
            db,
            actor_user_id=current_user.id,
            action="report_access_denied",
            resource_type="reports",
            resource_id=report_id,
            outcome="denied",
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied: you do not own or have active consent for this report.",
        )

    record_audit_log(
        db,
        actor_user_id=current_user.id,
        action="report_consent_accessed" if access_type == "shared_consent" else "report_viewed",
        resource_type="reports",
        resource_id=report.id,
        outcome="success",
    )
    dto = ReportSecureResponse.model_validate(report)
    dto.access_type = access_type
    return dto


@router.get("/{report_id}/download")
def download_report(
    report_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    """Decrypt and stream the original medical report file to owner or active consent holder."""
    own_profile = _get_optional_patient_profile(db, current_user)
    report, access_type = get_authorized_report(
        db, current_user=current_user, own_profile=own_profile, report_id=report_id
    )
    if report is None:
        if access_type == "deleted":
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Report not found.")
        record_audit_log(
            db,
            actor_user_id=current_user.id,
            action="report_download_denied",
            resource_type="reports",
            resource_id=report_id,
            outcome="denied",
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied: you do not own or have active consent to download this report.",
        )

    plaintext = decrypt_report_for_authorized_user(report)
    record_audit_log(
        db,
        actor_user_id=current_user.id,
        action="report_consent_downloaded" if access_type == "shared_consent" else "report_downloaded",
        resource_type="reports",
        resource_id=report.id,
        outcome="success",
    )

    safe_download_name = report.original_filename.replace('"', "")
    return Response(
        content=plaintext,
        media_type=report.mime_type,
        headers={
            "Content-Disposition": f'attachment; filename="{safe_download_name}"',
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.delete("/{report_id}", response_model=ReportDeleteResponse)
def delete_report(
    report_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ReportDeleteResponse:
    """Soft-delete a medical report and purge its encrypted blob. Strictly owner-only."""
    own_profile = _get_optional_patient_profile(db, current_user)
    report, access_type = get_authorized_report(
        db,
        current_user=current_user,
        own_profile=own_profile,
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
        detail="Report deleted and encrypted payload removed.",
    )
