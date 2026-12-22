import json
import logging
import uuid
from datetime import datetime, timezone
from typing import Optional

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai.explanation_engine import (
    EXPLANATION_ENGINE_VERSION,
    ExplanationMeasurementInput,
    GeneratedReportExplanation,
    generate_multilingual_report_explanation,
)
from app.ai.longitudinal_engine import build_all_parameter_summaries
from app.ai.longitudinal_engine import RawLongitudinalMeasurement
from app.ai.ocr_engine import OCRPageResult
from app.ai.parameter_extractor import extract_medical_parameters
from app.database.connection import set_rls_user_context
from app.models.explanation import ReportExplanation
from app.models.measurement import Measurement
from app.models.patient_profile import PatientProfile
from app.models.report import Report, ReportExtraction
from app.models.user import User
from app.models.verification import VerificationResult
from app.services.encryption_service import (
    DecryptionIntegrityError,
    EncryptionConfigurationError,
    decrypt_stored_text_payload,
    delete_stored_report_blob,
    encrypt_and_store_text_payload,
)
from app.services.report_service import get_authorized_report
from app.services.translation_service import TranslationProvider

logger = logging.getLogger("medguard.explanations")


def _to_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def build_and_persist_report_explanation(
    db: Session,
    *,
    current_user: User,
    own_profile: Optional[PatientProfile],
    report_id: uuid.UUID,
    language: str,
    persist_metadata: bool,
    allow_external_translation: bool = False,
    translation_provider_override: Optional[TranslationProvider] = None,
) -> tuple[GeneratedReportExplanation, Optional[ReportExplanation], Report]:
    """
    Generate a multilingual patient-friendly explanation using actual PostgreSQL
    measurements, verification status, and confirmed longitudinal history.
    Enforces ownership/consent and PostgreSQL RLS; stores provenance metadata only
    when invoked by the owning patient.
    """
    set_rls_user_context(db, current_user.id)
    report, access_type = get_authorized_report(
        db,
        current_user=current_user,
        own_profile=own_profile,
        report_id=report_id,
        require_owner=persist_metadata,
    )
    if report is None:
        if access_type == "deleted":
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Report not found.")
        detail = (
            "Access denied: only the owning patient can generate explanations for this report."
            if persist_metadata
            else "Access denied: you do not own or have active consent to view this report's explanation."
        )
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=detail)

    completed_extraction_id = db.execute(
        select(ReportExtraction.id)
        .where(
            ReportExtraction.report_id == report.id,
            ReportExtraction.extraction_status != "failed",
            ReportExtraction.extracted_text_storage_key.not_like("failed_%"),
        )
        .limit(1)
    ).scalar_one_or_none()
    if completed_extraction_id is None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A completed extraction is required before generating this report's explanation.",
        )

    is_owner = own_profile is not None and report.patient_id == own_profile.id

    # Fetch report measurements under PostgreSQL RLS
    meas_rows = list(
        db.execute(
            select(Measurement)
            .where(Measurement.report_id == report.id, Measurement.patient_id == report.patient_id)
            .order_by(Measurement.page_number.asc(), Measurement.created_at.asc())
        )
        .scalars()
        .all()
    )

    # Guard against legacy broken unconfirmed rows (e.g. duplicate TSH or '4 is' fragments)
    # by re-parsing the decrypted embedded text when available.
    has_legacy_broken_rows = any(
        (not m.patient_confirmed)
        and (
            m.original_value_text == "UNREADABLE"
            or (m.unit or "").strip().lower() in {"is", "are", "was", "to", "of", "the"}
        )
        for m in meas_rows
    )
    if has_legacy_broken_rows:
        ext_obj = get_latest_valid_extraction(db, report.id)
        if ext_obj is not None:
            try:
                raw_ext_json = decrypt_stored_text_payload(
                    storage_key=ext_obj.extracted_text_storage_key,
                    encryption_nonce=ext_obj.extracted_text_nonce,
                    encryption_tag=ext_obj.extracted_text_tag,
                    extraction_id=ext_obj.id,
                    report_id=report.id,
                    expected_checksum=ext_obj.extracted_text_checksum,
                )
                ext_payload = json.loads(raw_ext_json)
                pages_raw = ext_payload.get("pages") if isinstance(ext_payload, dict) else None
                if isinstance(pages_raw, list) and pages_raw:
                    page_objs = [
                        OCRPageResult(
                            page_number=int(p.get("page_number", 1)),
                            source_mode=str(p.get("source_mode", "pdf_embedded_text")),
                            text=str(p.get("text", "")),
                            confidence=p.get("confidence"),
                            low_quality_image=bool(p.get("low_quality_image", False)),
                        )
                        for p in pages_raw
                        if isinstance(p, dict)
                    ]
                    reparsed = extract_medical_parameters(page_objs)
                    if reparsed.parameters:
                        meas_rows = [
                            Measurement(
                                id=uuid.uuid4(),
                                patient_id=report.patient_id,
                                report_id=report.id,
                                test_name=p.test_name,
                                numerical_value=p.numerical_value,
                                original_value_text=p.original_value_text,
                                unit=p.unit,
                                reference_min=p.reference_min,
                                reference_max=p.reference_max,
                                reference_range_text=p.reference_range_text,
                                measured_at=p.measured_at,
                                page_number=p.page_number,
                                extraction_confidence=p.extraction_confidence,
                                needs_manual_confirmation=p.needs_manual_confirmation,
                                patient_confirmed=False,
                            )
                            for p in reparsed.parameters
                        ]
            except Exception:
                pass

    # Fetch latest verification status (fallback to report.verification_status)
    ver_row = (
        db.execute(
            select(VerificationResult)
            .where(VerificationResult.report_id == report.id)
            .order_by(VerificationResult.created_at.desc())
        )
        .scalars()
        .first()
    )
    ver_status = ver_row.verification_status if ver_row else report.verification_status

    # Hydrate authorized confirmed longitudinal history when available
    hist_meas_rows = list(
        db.execute(
            select(Measurement).where(
                Measurement.patient_id == report.patient_id,
                Measurement.patient_confirmed.is_(True),
            )
        )
        .scalars()
        .all()
    )
    hist_report_ids = {m.report_id for m in hist_meas_rows}
    hist_reports: dict[uuid.UUID, Report] = {}
    deleted_ids: set[uuid.UUID] = set()
    if hist_report_ids:
        for rep in (
            db.execute(
                select(Report).where(
                    Report.patient_id == report.patient_id,
                    Report.id.in_(hist_report_ids),
                )
            )
            .scalars()
            .all()
        ):
            if rep.deleted_at is not None:
                deleted_ids.add(rep.id)
            else:
                hist_reports[rep.id] = rep

    raw_hist = [
        RawLongitudinalMeasurement(
            measurement_id=hm.id,
            report_id=hm.report_id,
            report_filename=hist_reports[hm.report_id].original_filename if hm.report_id in hist_reports else "report",
            report_uploaded_at=_to_utc(hist_reports[hm.report_id].uploaded_at if hm.report_id in hist_reports else hm.created_at),
            raw_test_name=hm.test_name,
            numerical_value=hm.numerical_value,
            original_value_text=hm.original_value_text,
            unit=hm.unit,
            reference_min=hm.reference_min,
            reference_max=hm.reference_max,
            reference_range_text=hm.reference_range_text,
            measured_at=hm.measured_at,
            extraction_confidence=hm.extraction_confidence,
            needs_manual_confirmation=hm.needs_manual_confirmation,
            patient_confirmed=hm.patient_confirmed,
            confirmation_notes=hm.confirmation_notes,
        )
        for hm in hist_meas_rows
        if hm.report_id not in deleted_ids
    ]
    longitudinal_by_param = {
        s.parameter: s for s in build_all_parameter_summaries(raw_hist)
    }

    inputs = [
        ExplanationMeasurementInput(
            measurement_id=m.id,
            test_name=m.test_name,
            numerical_value=m.numerical_value,
            original_value_text=m.original_value_text,
            unit=m.unit,
            reference_min=m.reference_min,
            reference_max=m.reference_max,
            reference_range_text=m.reference_range_text,
            measured_at=m.measured_at,
            extraction_confidence=m.extraction_confidence,
            needs_manual_confirmation=m.needs_manual_confirmation,
            patient_confirmed=m.patient_confirmed,
        )
        for m in meas_rows
    ]

    generated = generate_multilingual_report_explanation(
        report_id=report.id,
        patient_id=report.patient_id,
        report_filename=report.original_filename,
        report_uploaded_at=_to_utc(report.uploaded_at),
        verification_status=ver_status,
        measurements=inputs,
        longitudinal_by_param=longitudinal_by_param,
        language=language,
        allow_external_translation=allow_external_translation,
        translation_provider_override=translation_provider_override,
    )

    existing_meta = db.execute(
        select(ReportExplanation).where(
            ReportExplanation.report_id == report.id,
            ReportExplanation.language == language,
        )
    ).scalar_one_or_none()

    # Only the owning patient can INSERT/UPDATE report_explanations under RLS
    if is_owner and (persist_metadata or existing_meta is None):
        source_ids_str = [str(mid) for mid in generated.source_measurement_ids]
        now_utc = datetime.now(timezone.utc)
        if existing_meta is None:
            existing_meta = ReportExplanation(
                report_id=report.id,
                patient_id=report.patient_id,
                language=language,
                explanation_version=generated.explanation_version,
                knowledge_base_version=generated.knowledge_base_version,
                source_measurement_ids_json=source_ids_str,
                generated_at=now_utc,
            )
            db.add(existing_meta)
        else:
            existing_meta.explanation_version = generated.explanation_version
            existing_meta.knowledge_base_version = generated.knowledge_base_version
            existing_meta.source_measurement_ids_json = source_ids_str
            existing_meta.generated_at = now_utc
        db.commit()
        set_rls_user_context(db, current_user.id)
        db.refresh(existing_meta)

    logger.info(
        "Report explanation built (report_id=%s, lang=%s, params=%d, safety=%s)",
        report.id,
        language,
        len(generated.terminology_explanations),
        generated.safety_check_passed,
    )
    return generated, existing_meta, report


def get_latest_valid_extraction(db: Session, report_id: uuid.UUID) -> Optional[ReportExtraction]:
    return (
        db.execute(
            select(ReportExtraction)
            .where(
                ReportExtraction.report_id == report_id,
                ReportExtraction.extraction_status != "failed",
                ReportExtraction.extracted_text_storage_key.not_like("failed_%"),
            )
            .order_by(ReportExtraction.extraction_timestamp.desc())
        )
        .scalars()
        .first()
    )


def load_persisted_explanation_json(
    db: Session,
    *,
    current_user: User,
    own_profile: Optional[PatientProfile],
    report_id: uuid.UUID,
    language: str,
) -> Optional[tuple[ReportExplanation, dict, Report]]:
    """
    Return the persisted encrypted explanation payload from PostgreSQL if it exists
    and is still fresh relative to the latest extraction and measurement IDs.
    """
    set_rls_user_context(db, current_user.id)
    report, _ = get_authorized_report(
        db,
        current_user=current_user,
        own_profile=own_profile,
        report_id=report_id,
        require_owner=False,
    )
    if report is None:
        return None

    latest_ext = get_latest_valid_extraction(db, report.id)
    if latest_ext is None:
        return None

    rec = db.execute(
        select(ReportExplanation).where(
            ReportExplanation.report_id == report.id,
            ReportExplanation.language == language,
        )
    ).scalar_one_or_none()
    if (
        rec is None
        or not rec.explanation_storage_key
        or not rec.explanation_nonce
        or not rec.explanation_tag
        or not rec.explanation_checksum
    ):
        return None

    if rec.explanation_version != EXPLANATION_ENGINE_VERSION:
        return None

    if _to_utc(rec.generated_at) < _to_utc(latest_ext.extraction_timestamp):
        return None

    current_meas_ids = sorted(
        str(mid)
        for mid in db.execute(
            select(Measurement.id).where(
                Measurement.report_id == report.id,
                Measurement.patient_id == report.patient_id,
            )
        )
        .scalars()
        .all()
    )
    stored_meas_ids = sorted(str(mid) for mid in (rec.source_measurement_ids_json or []))
    if current_meas_ids != stored_meas_ids:
        return None

    try:
        raw_json = decrypt_stored_text_payload(
            storage_key=rec.explanation_storage_key,
            encryption_nonce=rec.explanation_nonce,
            encryption_tag=rec.explanation_tag,
            extraction_id=rec.id,
            report_id=report.id,
            expected_checksum=rec.explanation_checksum,
        )
        payload = json.loads(raw_json)
        if not isinstance(payload, dict):
            return None
        return rec, payload, report
    except (EncryptionConfigurationError, DecryptionIntegrityError, json.JSONDecodeError):
        return None


def persist_full_explanation_payload(
    db: Session,
    *,
    current_user: User,
    own_profile: Optional[PatientProfile],
    report: Report,
    record_meta: Optional[ReportExplanation],
    language: str,
    response_dict: dict,
) -> Optional[ReportExplanation]:
    """
    Encrypt and persist the full generated explanation payload for the owning patient
    under PostgreSQL RLS without creating duplicate rows.
    """
    is_owner = own_profile is not None and report.patient_id == own_profile.id
    if not is_owner:
        return record_meta

    set_rls_user_context(db, current_user.id)
    if record_meta is None:
        record_meta = db.execute(
            select(ReportExplanation).where(
                ReportExplanation.report_id == report.id,
                ReportExplanation.language == language,
            )
        ).scalar_one_or_none()

    now_utc = datetime.now(timezone.utc)
    if record_meta is None:
        record_meta = ReportExplanation(
            id=uuid.uuid4(),
            report_id=report.id,
            patient_id=report.patient_id,
            language=language,
            explanation_version=str(response_dict.get("explanation_version") or EXPLANATION_ENGINE_VERSION),
            knowledge_base_version=str(response_dict.get("knowledge_base_version") or "kb-v1"),
            source_measurement_ids_json=[str(x) for x in response_dict.get("source_measurement_ids", [])],
            generated_at=now_utc,
        )
        db.add(record_meta)
        db.flush()

    old_key = record_meta.explanation_storage_key
    serialized = json.dumps(response_dict, ensure_ascii=False, default=str)
    try:
        enc_meta, checksum = encrypt_and_store_text_payload(
            serialized,
            extraction_id=record_meta.id,
            report_id=report.id,
        )
    except EncryptionConfigurationError:
        db.rollback()
        return record_meta

    record_meta.report_category = str(response_dict.get("report_category") or "")[:48] or None
    record_meta.report_subtype = str(response_dict.get("report_subtype") or "")[:64] or None
    record_meta.examination_date_text = (
        str(response_dict.get("report_date_text"))[:64]
        if response_dict.get("report_date_text")
        else None
    )
    record_meta.explanation_storage_key = enc_meta.storage_key
    record_meta.explanation_nonce = enc_meta.encryption_nonce
    record_meta.explanation_tag = enc_meta.encryption_tag
    record_meta.explanation_checksum = checksum
    record_meta.generated_at = now_utc
    db.commit()
    set_rls_user_context(db, current_user.id)
    db.refresh(record_meta)

    if old_key and old_key != enc_meta.storage_key:
        delete_stored_report_blob(old_key)

    return record_meta
