import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import get_current_patient_profile, get_current_user
from app.database.connection import get_db, set_rls_user_context
from app.models.patient_profile import PatientProfile
from app.models.user import User
from app.schemas.extraction import (
    ConfirmExtractionsRequest,
    ConfirmExtractionsResponse,
    ExtractedMeasurementDTO,
    ReportExtractionDetailResponse,
    ReportProcessResponse,
    UpdateClassificationRequest,
)
from app.services.audit_service import record_audit_log
from app.services.extraction_service import (
    confirm_owned_report_measurements,
    get_authorized_extraction_detail,
    list_report_measurements_authorized,
    process_owned_report_ocr,
    update_report_classification_and_reextract,
)
from app.services.report_service import get_authorized_report

router = APIRouter(prefix="/api/reports", tags=["OCR & Medical Data Extraction"])


def _get_optional_patient_profile(db: Session, user: User) -> PatientProfile | None:
    set_rls_user_context(db, user.id)
    return db.execute(
        select(PatientProfile).where(PatientProfile.user_id == user.id)
    ).scalar_one_or_none()


@router.post("/{report_id}/process", response_model=ReportProcessResponse)
def process_report_ocr(
    report_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    patient_profile: PatientProfile = Depends(get_current_patient_profile),
    db: Session = Depends(get_db),
) -> ReportProcessResponse:
    """
    Decrypt an owned report temporarily, run PDF/OpenCV/Tesseract OCR,
    extract structured medical parameters, encrypt OCR text, and persist measurements.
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
            action="report_process_denied",
            resource_type="reports",
            resource_id=report_id,
            outcome="denied",
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied: only the owning patient can process this report.",
        )

    extraction, measurements, pages, warnings = process_owned_report_ocr(
        db,
        current_user=current_user,
        patient_profile=patient_profile,
        report=report,
    )
    record_audit_log(
        db,
        actor_user_id=current_user.id,
        action="report_ocr_processed",
        resource_type="report_extractions",
        resource_id=extraction.id,
        outcome="success",
    )

    detail = ReportExtractionDetailResponse(
        id=extraction.id,
        report_id=extraction.report_id,
        extraction_status=extraction.extraction_status,
        ocr_engine=extraction.ocr_engine,
        page_count=extraction.page_count,
        average_confidence=extraction.average_confidence,
        error_message=extraction.error_message,
        extraction_timestamp=extraction.extraction_timestamp,
        warnings=warnings,
        pages=pages,
        measurements_count=len(measurements),
    )
    # Hydrate classification & structured_document from the authorized detail helper
    hydrated = get_authorized_extraction_detail(
        db,
        current_user=current_user,
        own_profile=patient_profile,
        report_id=report.id,
    )
    detail.classification = hydrated.classification
    detail.structured_document = hydrated.structured_document
    return ReportProcessResponse(
        report_id=report.id,
        processing_status=report.processing_status,
        extraction=detail,
        measurements=[ExtractedMeasurementDTO.model_validate(m) for m in measurements],
    )


@router.get("/{report_id}/extraction", response_model=ReportExtractionDetailResponse)
def get_report_extraction(
    report_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ReportExtractionDetailResponse:
    """Retrieve OCR extraction metadata and decrypted page text for owner or consented family member."""
    own_profile = _get_optional_patient_profile(db, current_user)
    detail = get_authorized_extraction_detail(
        db,
        current_user=current_user,
        own_profile=own_profile,
        report_id=report_id,
    )
    record_audit_log(
        db,
        actor_user_id=current_user.id,
        action="report_extraction_viewed",
        resource_type="report_extractions",
        resource_id=detail.id,
        outcome="success",
    )
    return detail


@router.get("/{report_id}/measurements", response_model=list[ExtractedMeasurementDTO])
def get_report_measurements(
    report_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[ExtractedMeasurementDTO]:
    """Retrieve structured medical measurements extracted from a report."""
    own_profile = _get_optional_patient_profile(db, current_user)
    measurements = list_report_measurements_authorized(
        db,
        current_user=current_user,
        own_profile=own_profile,
        report_id=report_id,
    )
    record_audit_log(
        db,
        actor_user_id=current_user.id,
        action="report_measurements_viewed",
        resource_type="reports",
        resource_id=report_id,
        outcome="success",
    )
    return [ExtractedMeasurementDTO.model_validate(m) for m in measurements]


@router.post("/{report_id}/confirm-extractions", response_model=ConfirmExtractionsResponse)
def confirm_report_extractions(
    report_id: uuid.UUID,
    payload: ConfirmExtractionsRequest,
    current_user: User = Depends(get_current_user),
    patient_profile: PatientProfile = Depends(get_current_patient_profile),
    db: Session = Depends(get_db),
) -> ConfirmExtractionsResponse:
    """Allow the owning patient to confirm or correct extracted parameter values."""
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
            action="report_confirmation_denied",
            resource_type="reports",
            resource_id=report_id,
            outcome="denied",
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied: only the owning patient can confirm or edit extracted measurements.",
        )

    updated_count, measurements = confirm_owned_report_measurements(
        db,
        current_user=current_user,
        patient_profile=patient_profile,
        report=report,
        payload=payload,
    )
    record_audit_log(
        db,
        actor_user_id=current_user.id,
        action="report_extractions_confirmed",
        resource_type="reports",
        resource_id=report.id,
        outcome="success",
    )
    return ConfirmExtractionsResponse(
        report_id=report.id,
        updated_count=updated_count,
        measurements=[ExtractedMeasurementDTO.model_validate(m) for m in measurements],
    )


@router.post("/{report_id}/classification", response_model=ReportExtractionDetailResponse)
def update_report_classification(
    report_id: uuid.UUID,
    payload: UpdateClassificationRequest,
    current_user: User = Depends(get_current_user),
    patient_profile: PatientProfile = Depends(get_current_patient_profile),
    db: Session = Depends(get_db),
) -> ReportExtractionDetailResponse:
    """Confirm or override the detected report category/subtype and re-run type-specific extraction."""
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
            action="report_classification_denied",
            resource_type="reports",
            resource_id=report_id,
            outcome="denied",
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied: only the owning patient can update report classification.",
        )

    detail = update_report_classification_and_reextract(
        db,
        current_user=current_user,
        patient_profile=patient_profile,
        report=report,
        category=payload.category,
        subtype=payload.subtype,
    )
    record_audit_log(
        db,
        actor_user_id=current_user.id,
        action="report_classification_updated",
        resource_type="reports",
        resource_id=report.id,
        outcome="success",
    )
    return detail
