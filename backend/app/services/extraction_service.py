import json
import logging
import os
import tempfile
import uuid
from pathlib import Path
from typing import Optional

from fastapi import HTTPException, status
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.ai.ocr_engine import OCRExtractionError, OCRPageResult, TesseractUnavailableError, extract_document_pages
from app.ai.condition_matching import extract_documented_condition
from app.ai.parameter_extractor import extract_medical_parameters
from app.ai.report_classifier import (
    CATEGORY_DISPLAY_LABELS,
    SUBTYPE_DISPLAY_LABELS,
    classify_medical_document,
    validate_category_and_subtype,
)
from app.ai.type_specific_extractors import extract_structured_document
from app.core.config import get_settings
from app.database.connection import set_rls_user_context
from app.models.measurement import Measurement
from app.models.patient_profile import PatientProfile
from app.models.report import Report, ReportExtraction
from app.models.user import User
from app.schemas.extraction import (
    ConfirmExtractionsRequest,
    ExtractedPagePreview,
    ReportClassificationDTO,
    ReportExtractionDetailResponse,
)
from app.services.encryption_service import (
    DecryptionIntegrityError,
    EncryptionConfigurationError,
    decrypt_stored_text_payload,
    delete_stored_report_blob,
    encrypt_and_store_text_payload,
)
from app.services.report_service import (
    _has_active_report_consent,
    decrypt_report_for_authorized_user,
    get_authorized_report,
)

logger = logging.getLogger("medguard.ocr")

_MIME_TO_EXT = {
    "application/pdf": ".pdf",
    "image/jpeg": ".jpg",
    "image/jpg": ".jpg",
    "image/png": ".png",
}


def process_owned_report_ocr(
    db: Session,
    *,
    current_user: User,
    patient_profile: PatientProfile,
    report: Report,
) -> tuple[ReportExtraction, list[Measurement], list[ExtractedPagePreview], list[str]]:
    """
    Securely decrypt an owned report to an isolated temporary file, execute OCR and
    parameter extraction, delete the temporary file in `finally:`, encrypt extracted text,
    and persist extraction metadata & measurements under PostgreSQL RLS.
    Never logs extracted medical report content.
    """
    logger.info("OCR processing started (report_id=%s, mime_type=%s)", report.id, report.mime_type)
    plaintext_bytes = decrypt_report_for_authorized_user(report)

    ext = _MIME_TO_EXT.get(report.mime_type.lower(), ".bin")
    temp_root = Path(get_settings().PRIVATE_STORAGE_DIR).resolve() / "_tmp_ocr"
    temp_root.mkdir(parents=True, exist_ok=True)

    temp_file_path: Optional[Path] = None
    try:
        with tempfile.TemporaryDirectory(dir=str(temp_root), prefix="ocr_") as tmp_dir:
            temp_file_path = Path(tmp_dir) / f"payload_{uuid.uuid4().hex}{ext}"
            temp_file_path.write_bytes(plaintext_bytes)
            # Release in-memory copy promptly after writing protected temp file
            del plaintext_bytes

            ocr_result = extract_document_pages(
                file_path=temp_file_path,
                mime_type=report.mime_type,
            )
    except TesseractUnavailableError as exc:
        logger.warning("OCR unavailable (report_id=%s): Tesseract binary missing", report.id)
        _record_failed_extraction(
            db,
            current_user=current_user,
            report=report,
            ocr_engine="tesseract_missing",
            error_message=str(exc)[:500],
        )
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc
    except OCRExtractionError as exc:
        logger.warning("OCR processing failed (report_id=%s, reason=%s)", report.id, type(exc).__name__)
        _record_failed_extraction(
            db,
            current_user=current_user,
            report=report,
            ocr_engine="ocr_pipeline",
            error_message=str(exc)[:500],
        )
        raise HTTPException(
            status_code=422,
            detail=str(exc),
        ) from exc
    finally:
        # Defense-in-depth cleanup verification
        if temp_file_path is not None and temp_file_path.exists():
            try:
                os.remove(temp_file_path)
            except OSError:
                pass

    has_any_text = any(p.text.strip() for p in ocr_result.pages)
    if not has_any_text:
        msg = "OCR returned empty text output; document may be blank or unreadable."
        logger.warning("Empty OCR output (report_id=%s)", report.id)
        _record_failed_extraction(
            db,
            current_user=current_user,
            report=report,
            ocr_engine=ocr_result.ocr_engine,
            error_message=msg,
            page_count=ocr_result.page_count,
            average_confidence=ocr_result.average_confidence,
        )
        raise HTTPException(
            status_code=422,
            detail=msg,
        )

    classification = classify_medical_document(ocr_result.pages, filename=report.original_filename)
    warnings = list(ocr_result.warnings)

    parsed_params = []
    structured_doc_dict: Optional[dict] = None
    report_date_text: Optional[str] = None

    if classification.category == "laboratory":
        parsed = extract_medical_parameters(ocr_result.pages)
        parsed_params = parsed.parameters
        if not parsed_params:
            warnings.append("No structured laboratory parameters were recognized in the extracted text.")
        extraction_status = "completed" if parsed_params else "completed_no_parameters"
        report_status = "extracted" if parsed_params else "extracted_no_parameters"
    else:
        structured = extract_structured_document(
            category=classification.category,
            subtype=classification.subtype,
            pages=ocr_result.pages,
        )
        structured_doc_dict = structured.to_dict()
        report_date_text = structured.report_date_text
        warnings.extend(structured.warnings)
        if classification.category == "unknown":
            extraction_status = "completed_unsupported"
            report_status = "unsupported_document"
        else:
            extraction_status = "completed_structured"
            report_status = "extracted"

    if classification.needs_user_confirmation and classification.ambiguity_reason:
        warnings.append(classification.ambiguity_reason)

    pages_payload = [
        {
            "page_number": p.page_number,
            "source_mode": p.source_mode,
            "text": p.text,
            "confidence": p.confidence,
            "low_quality_image": p.low_quality_image,
            "orientation_rotated_deg": p.orientation_rotated_deg,
            "perspective_corrected": p.perspective_corrected,
        }
        for p in ocr_result.pages
    ]
    classification_dict = classification.to_dict()
    classification_dict["patient_confirmed"] = False
    documented_condition = extract_documented_condition(
        pages=pages_payload,
        structured_document=structured_doc_dict,
    )

    serialized_payload = json.dumps(
        {
            "pages": pages_payload,
            "warnings": warnings,
            "classification": classification_dict,
            "structured_document": structured_doc_dict,
            "documented_condition": documented_condition,
        },
        ensure_ascii=False,
    )

    extraction_id = uuid.uuid4()
    try:
        enc_meta, text_checksum = encrypt_and_store_text_payload(
            serialized_payload,
            extraction_id=extraction_id,
            report_id=report.id,
        )
    except EncryptionConfigurationError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Encryption key is not configured for storing OCR output.",
        ) from exc

    set_rls_user_context(db, current_user.id)
    try:
        # Remove prior unconfirmed/previous extraction measurements on re-process for clean idempotency
        prior_extractions = (
            db.execute(select(ReportExtraction).where(ReportExtraction.report_id == report.id))
            .scalars()
            .all()
        )
        prior_keys = [pe.extracted_text_storage_key for pe in prior_extractions]
        if prior_extractions:
            db.execute(delete(ReportExtraction).where(ReportExtraction.report_id == report.id))
        db.execute(delete(Measurement).where(Measurement.report_id == report.id))

        extraction = ReportExtraction(
            id=extraction_id,
            report_id=report.id,
            extracted_text_storage_key=enc_meta.storage_key,
            extracted_text_nonce=enc_meta.encryption_nonce,
            extracted_text_tag=enc_meta.encryption_tag,
            extracted_text_checksum=text_checksum,
            extraction_status=extraction_status,
            ocr_engine=ocr_result.ocr_engine,
            page_count=ocr_result.page_count,
            average_confidence=ocr_result.average_confidence,
            error_message=None,
        )
        db.add(extraction)

        new_measurements: list[Measurement] = []
        for param in parsed_params:
            m = Measurement(
                patient_id=patient_profile.id,
                report_id=report.id,
                test_name=param.test_name,
                numerical_value=param.numerical_value,
                original_value_text=param.original_value_text,
                unit=param.unit,
                reference_min=param.reference_min,
                reference_max=param.reference_max,
                reference_range_text=param.reference_range_text,
                measured_at=param.measured_at,
                page_number=param.page_number,
                extraction_confidence=param.extraction_confidence,
                needs_manual_confirmation=param.needs_manual_confirmation,
                patient_confirmed=False,
            )
            db.add(m)
            new_measurements.append(m)

        report.processing_status = report_status
        report.report_category = classification.category
        report.report_subtype = classification.subtype
        report.classification_confidence = classification.confidence
        report.classification_method = classification.classification_method
        report.classification_confirmed = False
        report.report_date_text = report_date_text[:64] if report_date_text else None
        db.commit()

        set_rls_user_context(db, current_user.id)
        db.refresh(extraction)
        for m in new_measurements:
            db.refresh(m)

        for old_key in prior_keys:
            if not old_key.startswith("failed_"):
                delete_stored_report_blob(old_key)

        logger.info(
            "OCR processing completed (report_id=%s, status=%s, pages=%d, measurements=%d)",
            report.id,
            extraction_status,
            ocr_result.page_count,
            len(new_measurements),
        )
        # Automatically extract explicit follow-up instructions & create/reconcile reminders
        try:
            from app.services.followup_reminder_service import sync_auto_followup_reminders_for_report

            sync_auto_followup_reminders_for_report(
                db,
                current_user=current_user,
                patient_profile=patient_profile,
                report=report,
                extracted_text=ocr_result.combined_text,
            )
        except Exception as exc:
            logger.warning(
                "Auto follow-up extraction skipped due to non-fatal error (report_id=%s, type=%s)",
                report.id,
                type(exc).__name__,
            )

        page_dtos = [ExtractedPagePreview(**p) for p in pages_payload]
        return extraction, new_measurements, page_dtos, warnings
    except Exception:
        db.rollback()
        delete_stored_report_blob(enc_meta.storage_key)
        raise


def _record_failed_extraction(
    db: Session,
    *,
    current_user: User,
    report: Report,
    ocr_engine: str,
    error_message: str,
    page_count: int = 0,
    average_confidence: Optional[float] = None,
) -> None:
    """Persist failed extraction status cleanly without storing sensitive content."""
    set_rls_user_context(db, current_user.id)
    report.processing_status = "extraction_failed"
    db.add(
        ReportExtraction(
            id=uuid.uuid4(),
            report_id=report.id,
            extracted_text_storage_key=f"failed_{uuid.uuid4().hex}",
            extracted_text_nonce="",
            extracted_text_tag="",
            extracted_text_checksum="",
            extraction_status="failed",
            ocr_engine=ocr_engine,
            page_count=page_count,
            average_confidence=average_confidence,
            error_message=error_message[:500],
        )
    )
    db.commit()


def get_authorized_extraction_detail(
    db: Session,
    *,
    current_user: User,
    own_profile: Optional[PatientProfile],
    report_id: uuid.UUID,
) -> ReportExtractionDetailResponse:
    """Fetch extraction metadata and decrypt OCR pages for an owner or consented user."""
    report, access_type = get_authorized_report(
        db,
        current_user=current_user,
        own_profile=own_profile,
        report_id=report_id,
    )
    if report is None:
        if access_type == "deleted":
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Report not found.")
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied: you do not own or have active consent for this report.",
        )

    set_rls_user_context(db, current_user.id)
    extraction = (
        db.execute(
            select(ReportExtraction)
            .where(ReportExtraction.report_id == report.id)
            .order_by(ReportExtraction.extraction_timestamp.desc())
        )
        .scalars()
        .first()
    )
    if extraction is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No OCR extraction exists for this report yet. Trigger POST /api/reports/{report_id}/process first.",
        )

    measurements_count = len(
        db.execute(select(Measurement.id).where(Measurement.report_id == report.id)).scalars().all()
    )

    pages: list[ExtractedPagePreview] = []
    warnings: list[str] = []
    classification_dto: Optional[ReportClassificationDTO] = None
    structured_doc: Optional[dict] = None
    if extraction.extraction_status != "failed" and not extraction.extracted_text_storage_key.startswith("failed_"):
        try:
            raw_json = decrypt_stored_text_payload(
                storage_key=extraction.extracted_text_storage_key,
                encryption_nonce=extraction.extracted_text_nonce,
                encryption_tag=extraction.extracted_text_tag,
                extraction_id=extraction.id,
                report_id=report.id,
                expected_checksum=extraction.extracted_text_checksum,
            )
            parsed_json = json.loads(raw_json)
            pages = [ExtractedPagePreview(**p) for p in parsed_json.get("pages", [])]
            warnings = list(parsed_json.get("warnings", []))
            if parsed_json.get("classification"):
                cls_data = dict(parsed_json["classification"])
                cls_data["patient_confirmed"] = bool(report.classification_confirmed)
                classification_dto = ReportClassificationDTO(**cls_data)
            structured_doc = parsed_json.get("structured_document")
        except (DecryptionIntegrityError, EncryptionConfigurationError, json.JSONDecodeError) as exc:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Failed to decrypt OCR extraction payload.",
            ) from exc

    if classification_dto is None and report.report_category:
        cat = report.report_category
        sub = report.report_subtype or "unknown"
        classification_dto = ReportClassificationDTO(
            category=cat,
            subtype=sub,
            category_label=CATEGORY_DISPLAY_LABELS.get(cat, cat),
            subtype_label=SUBTYPE_DISPLAY_LABELS.get(sub, sub),
            confidence=report.classification_confidence or 0.0,
            classification_method=report.classification_method or "legacy",
            needs_user_confirmation=not report.classification_confirmed,
            patient_confirmed=bool(report.classification_confirmed),
        )

    return ReportExtractionDetailResponse(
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
        measurements_count=measurements_count,
        classification=classification_dto,
        structured_document=structured_doc,
    )


def list_report_measurements_authorized(
    db: Session,
    *,
    current_user: User,
    own_profile: Optional[PatientProfile],
    report_id: uuid.UUID,
) -> list[Measurement]:
    """Return measurements for a report when user is owner or has active measurement/full consent."""
    set_rls_user_context(db, current_user.id)
    report = db.execute(select(Report).where(Report.id == report_id)).scalar_one_or_none()
    if report is None:
        # Check if user has measurement-only consent (RLS on reports hides report if scope=read_measurements)
        meas = list(
            db.execute(
                select(Measurement)
                .where(Measurement.report_id == report_id)
                .order_by(Measurement.page_number.asc(), Measurement.created_at.asc())
            )
            .scalars()
            .all()
        )
        if meas and _has_active_report_consent(
            db,
            patient_id=meas[0].patient_id,
            user_id=current_user.id,
            report_id=report_id,
            required_scopes={"full", "read_measurements"},
        ):
            return meas
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied: you do not own or have active consent for this report's measurements.",
        )

    if report.deleted_at is not None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Report not found.")

    is_owner = own_profile is not None and report.patient_id == own_profile.id
    if not is_owner and not _has_active_report_consent(
        db,
        patient_id=report.patient_id,
        user_id=current_user.id,
        report_id=report.id,
        required_scopes={"full", "read_reports", "read_measurements"},
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied: you do not own or have active consent for this report's measurements.",
        )

    return list(
        db.execute(
            select(Measurement)
            .where(Measurement.report_id == report.id)
            .order_by(Measurement.page_number.asc(), Measurement.created_at.asc())
        )
        .scalars()
        .all()
    )


def confirm_owned_report_measurements(
    db: Session,
    *,
    current_user: User,
    patient_profile: PatientProfile,
    report: Report,
    payload: ConfirmExtractionsRequest,
) -> tuple[int, list[Measurement]]:
    """Allow the owning patient to confirm or correct extracted measurement values."""
    set_rls_user_context(db, current_user.id)
    updated_count = 0

    for item in payload.confirmations:
        meas = db.execute(
            select(Measurement).where(
                Measurement.id == item.measurement_id,
                Measurement.report_id == report.id,
                Measurement.patient_id == patient_profile.id,
            )
        ).scalar_one_or_none()
        if meas is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Measurement {item.measurement_id} not found on this report.",
            )

        if item.test_name is not None:
            meas.test_name = item.test_name.strip()
        if item.numerical_value is not None:
            meas.numerical_value = item.numerical_value
        if item.original_value_text is not None:
            meas.original_value_text = item.original_value_text
        if item.unit is not None:
            meas.unit = item.unit.strip()
        if item.reference_min is not None:
            meas.reference_min = item.reference_min
        if item.reference_max is not None:
            meas.reference_max = item.reference_max
        if item.reference_range_text is not None:
            meas.reference_range_text = item.reference_range_text.strip()
        if item.measured_at is not None:
            meas.measured_at = item.measured_at
        if item.confirmation_notes is not None:
            meas.confirmation_notes = item.confirmation_notes.strip()

        meas.patient_confirmed = item.patient_confirmed
        if item.patient_confirmed:
            meas.needs_manual_confirmation = False
        updated_count += 1

    db.commit()
    set_rls_user_context(db, current_user.id)
    all_measurements = list(
        db.execute(
            select(Measurement)
            .where(Measurement.report_id == report.id)
            .order_by(Measurement.page_number.asc(), Measurement.created_at.asc())
        )
        .scalars()
        .all()
    )
    return updated_count, all_measurements


def update_report_classification_and_reextract(
    db: Session,
    *,
    current_user: User,
    patient_profile: PatientProfile,
    report: Report,
    category: str,
    subtype: Optional[str] = None,
) -> ReportExtractionDetailResponse:
    """
    Allow the owning patient to confirm or correct the detected report type and
    re-run type-specific extraction directly on the encrypted OCR pages without re-uploading.
    """
    try:
        norm_cat, norm_sub = validate_category_and_subtype(category, subtype)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    set_rls_user_context(db, current_user.id)
    extraction = (
        db.execute(
            select(ReportExtraction)
            .where(ReportExtraction.report_id == report.id)
            .order_by(ReportExtraction.extraction_timestamp.desc())
        )
        .scalars()
        .first()
    )
    if extraction is None or extraction.extraction_status == "failed":
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No completed OCR extraction exists to re-classify. Process the report first.",
        )

    raw_json = decrypt_stored_text_payload(
        storage_key=extraction.extracted_text_storage_key,
        encryption_nonce=extraction.extracted_text_nonce,
        encryption_tag=extraction.extracted_text_tag,
        extraction_id=extraction.id,
        report_id=report.id,
        expected_checksum=extraction.extracted_text_checksum,
    )
    parsed_json = json.loads(raw_json)
    page_objs = [
        OCRPageResult(
            page_number=int(p["page_number"]),
            source_mode=p["source_mode"],
            text=p["text"],
            confidence=p.get("confidence"),
            low_quality_image=bool(p.get("low_quality_image", False)),
            orientation_rotated_deg=int(p.get("orientation_rotated_deg", 0)),
            perspective_corrected=bool(p.get("perspective_corrected", False)),
        )
        for p in parsed_json.get("pages", [])
    ]

    warnings: list[str] = []
    structured_doc_dict: Optional[dict] = None
    new_measurements: list[Measurement] = []

    db.execute(delete(Measurement).where(Measurement.report_id == report.id))

    if norm_cat == "laboratory":
        parsed = extract_medical_parameters(page_objs)
        for param in parsed.parameters:
            m = Measurement(
                patient_id=patient_profile.id,
                report_id=report.id,
                test_name=param.test_name,
                numerical_value=param.numerical_value,
                original_value_text=param.original_value_text,
                unit=param.unit,
                reference_min=param.reference_min,
                reference_max=param.reference_max,
                reference_range_text=param.reference_range_text,
                measured_at=param.measured_at,
                page_number=param.page_number,
                extraction_confidence=param.extraction_confidence,
                needs_manual_confirmation=param.needs_manual_confirmation,
                patient_confirmed=False,
            )
            db.add(m)
            new_measurements.append(m)
        extraction.extraction_status = "completed" if new_measurements else "completed_no_parameters"
        report.processing_status = "extracted" if new_measurements else "extracted_no_parameters"
        report.report_date_text = None
    else:
        structured = extract_structured_document(
            category=norm_cat,
            subtype=norm_sub,
            pages=page_objs,
        )
        structured_doc_dict = structured.to_dict()
        warnings.extend(structured.warnings)
        extraction.extraction_status = "completed_unsupported" if norm_cat == "unknown" else "completed_structured"
        report.processing_status = "unsupported_document" if norm_cat == "unknown" else "extracted"
        report.report_date_text = structured.report_date_text[:64] if structured.report_date_text else None

    cls_dict = {
        "category": norm_cat,
        "subtype": norm_sub,
        "category_label": CATEGORY_DISPLAY_LABELS.get(norm_cat, norm_cat),
        "subtype_label": SUBTYPE_DISPLAY_LABELS.get(norm_sub, norm_sub),
        "confidence": 1.0,
        "classification_method": "patient_override",
        "needs_user_confirmation": False,
        "ambiguity_reason": None,
        "evidence": ["confirmed or selected by patient"],
        "alternatives": [],
        "ml_classifier_status": "pending_dataset",
        "patient_confirmed": True,
    }

    old_storage_key = extraction.extracted_text_storage_key
    documented_condition = extract_documented_condition(
        pages=parsed_json.get("pages", []),
        structured_document=structured_doc_dict,
    )
    new_payload = json.dumps(
        {
            "pages": parsed_json.get("pages", []),
            "warnings": warnings,
            "classification": cls_dict,
            "structured_document": structured_doc_dict,
            "documented_condition": documented_condition,
        },
        ensure_ascii=False,
    )
    enc_meta, text_checksum = encrypt_and_store_text_payload(
        new_payload,
        extraction_id=extraction.id,
        report_id=report.id,
    )
    extraction.extracted_text_storage_key = enc_meta.storage_key
    extraction.extracted_text_nonce = enc_meta.encryption_nonce
    extraction.extracted_text_tag = enc_meta.encryption_tag
    extraction.extracted_text_checksum = text_checksum

    report.report_category = norm_cat
    report.report_subtype = norm_sub
    report.classification_confidence = 1.0
    report.classification_method = "patient_override"
    report.classification_confirmed = True
    db.commit()

    if old_storage_key and not old_storage_key.startswith("failed_") and old_storage_key != enc_meta.storage_key:
        delete_stored_report_blob(old_storage_key)

    return ReportExtractionDetailResponse(
        id=extraction.id,
        report_id=extraction.report_id,
        extraction_status=extraction.extraction_status,
        ocr_engine=extraction.ocr_engine,
        page_count=extraction.page_count,
        average_confidence=extraction.average_confidence,
        error_message=extraction.error_message,
        extraction_timestamp=extraction.extraction_timestamp,
        warnings=warnings,
        pages=[ExtractedPagePreview(**p) for p in parsed_json.get("pages", [])],
        measurements_count=len(new_measurements),
        classification=ReportClassificationDTO(**cls_dict),
        structured_document=structured_doc_dict,
    )
