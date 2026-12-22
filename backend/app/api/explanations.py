import json
import uuid
from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Body, Depends, HTTPException, Query, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai.medical_knowledge_base import get_knowledge_base_metadata
from app.ai.ocr_engine import OCRPageResult
from app.ai.radiology_explainer import build_radiology_patient_summary
from app.ai.seven_section_report_summary import build_seven_section_report_summary
from app.ai.report_classifier import (
    CATEGORY_DISPLAY_LABELS,
    NON_MEDICAL_REJECTION_MESSAGE,
    SUBTYPE_DISPLAY_LABELS,
    UNCERTAIN_DOCUMENT_MESSAGE,
    classify_medical_document,
)
from app.ai.type_specific_extractors import extract_structured_document
from app.core.security import get_current_patient_profile, get_current_user
from app.database.connection import get_db, set_rls_user_context
from app.models.patient_profile import PatientProfile
from app.models.report import Report, ReportExtraction
from app.models.user import User
from app.schemas.explanation import (
    ExplanationGenerateRequest,
    ParameterExplanationDTO,
    ReportExplanationResponse,
)
from app.services.audit_service import record_audit_log
from app.services.encryption_service import (
    DecryptionIntegrityError,
    EncryptionConfigurationError,
    decrypt_stored_text_payload,
)
from app.services.explanation_service import (
    build_and_persist_report_explanation,
    load_persisted_explanation_json,
    persist_full_explanation_payload,
)
from app.services.translation_service import normalize_explanation_language

router = APIRouter(prefix="/api/reports", tags=["Multilingual Report Explanations"])


def _get_optional_patient_profile(db: Session, user: User) -> PatientProfile | None:
    set_rls_user_context(db, user.id)
    return db.execute(
        select(PatientProfile).where(PatientProfile.user_id == user.id)
    ).scalar_one_or_none()


def _resolve_requested_language(raw_lang: Optional[str], own_profile: Optional[PatientProfile]) -> str:
    if raw_lang is not None and raw_lang.strip():
        try:
            return normalize_explanation_language(raw_lang)
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=str(exc),
            ) from exc
    if own_profile and own_profile.preferred_language:
        try:
            return normalize_explanation_language(own_profile.preferred_language)
        except ValueError:
            return "en"
    return "en"


def _load_extraction_payload(db: Session, report: Report) -> Optional[dict]:
    extraction = (
        db.execute(
            select(ReportExtraction)
            .where(
                ReportExtraction.report_id == report.id,
                ReportExtraction.extraction_status != "failed",
                ReportExtraction.extracted_text_storage_key.not_like("failed_%"),
            )
            .order_by(ReportExtraction.extraction_timestamp.desc())
        )
        .scalars()
        .first()
    )
    if (
        extraction is None
        or extraction.extraction_status == "failed"
        or extraction.extracted_text_storage_key.startswith("failed_")
    ):
        return None

    try:
        raw_json = decrypt_stored_text_payload(
            storage_key=extraction.extracted_text_storage_key,
            encryption_nonce=extraction.extracted_text_nonce,
            encryption_tag=extraction.extracted_text_tag,
            extraction_id=extraction.id,
            report_id=report.id,
            expected_checksum=extraction.extracted_text_checksum,
        )
    except EncryptionConfigurationError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Encrypted report extraction is unavailable.",
        ) from exc
    except DecryptionIntegrityError as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Stored report extraction failed integrity validation.",
        ) from exc

    try:
        payload = json.loads(raw_json)
    except json.JSONDecodeError as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Stored report extraction is not valid JSON.",
        ) from exc
    if not isinstance(payload, dict):
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Stored report extraction has an invalid structure.",
        )
    return payload


def _hydrate_non_lab_context(
    db: Session, report: Report, language: str = "en"
) -> tuple[str, str, Optional[str], Optional[dict], Optional[dict]]:
    """
    Load and decrypt non-laboratory extraction context for radiology, cardiology,
    pathology, prescription, and clinical summary explanations.
    Re-parses OCR text in memory if an older extraction predates the improved section parser.
    """
    category = report.report_category or "unknown"
    subtype = report.report_subtype or "unknown"
    if category == "laboratory":
        return category, subtype, report.report_date_text, None, None

    parsed = _load_extraction_payload(db, report)
    if parsed is None:
        return category, subtype, report.report_date_text, None, None

    page_objs = [
        OCRPageResult(
            page_number=int(p["page_number"]),
            source_mode=p["source_mode"],
            text=p["text"],
            confidence=p.get("confidence"),
            low_quality_image=bool(p.get("low_quality_image", False)),
        )
        for p in parsed.get("pages", [])
    ]
    raw_text = "\n".join(p.text for p in page_objs if p.text)

    if category == "unknown" and raw_text:
        cls_res = classify_medical_document(page_objs, filename=report.original_filename)
        category = cls_res.category
        subtype = cls_res.subtype
    elif category == "radiology" and subtype == "ct_scan" and raw_text:
        cls_res = classify_medical_document(page_objs, filename=report.original_filename)
        if cls_res.subtype == "ct_paranasal_sinuses":
            subtype = cls_res.subtype

    structured_dict = parsed.get("structured_document")
    needs_reparse = not structured_dict
    if category == "radiology" and structured_dict:
        secs = structured_dict.get("sections") or {}
        if not secs.get("findings") or not secs.get("impression"):
            needs_reparse = True

    if needs_reparse and category != "laboratory" and page_objs:
        fresh = extract_structured_document(category=category, subtype=subtype, pages=page_objs)
        structured_dict = fresh.to_dict()

    report_date_text = (structured_dict or {}).get("report_date_text") or report.report_date_text
    radiology_summary: Optional[dict] = None
    if category == "radiology" and structured_dict:
        subtype_label = SUBTYPE_DISPLAY_LABELS.get(subtype, subtype.replace("_", " ").title())
        radiology_summary = build_radiology_patient_summary(
            subtype_label=subtype_label,
            sections=structured_dict.get("sections") or {},
            raw_text=raw_text,
            language=language,
        )

    return category, subtype, report_date_text, structured_dict, radiology_summary


def _load_full_report_raw_text(db: Session, report: Report) -> str:
    parsed = _load_extraction_payload(db, report)
    if parsed is None:
        return ""
    pages = parsed.get("pages")
    if not isinstance(pages, list):
        return ""
    return "\n".join(
        page["text"]
        for page in pages
        if isinstance(page, dict) and isinstance(page.get("text"), str) and page["text"]
    )


def _to_response(
    generated, record_meta, db: Session, report: Report, actor_user_id: uuid.UUID
) -> ReportExplanationResponse:
    set_rls_user_context(db, actor_user_id)
    kb_meta = get_knowledge_base_metadata()
    parsed_payload = _load_extraction_payload(db, report)
    cls_meta = (parsed_payload or {}).get("classification") or {}
    cat, sub, rep_date, structured_doc, rad_summary = _hydrate_non_lab_context(
        db, report, language=generated.language
    )

    if cat == "unknown":
        doc_status = cls_meta.get("document_status")
        if doc_status not in {"non_medical", "uncertain"}:
            ambiguity = str(cls_meta.get("ambiguity_reason") or "").lower()
            non_med_markers = ("bill", "invoice", "identity", "aadhaar", "bank", "marksheet", "resume", "assignment", "question paper", "non-medical")
            doc_status = "non_medical" if any(m in ambiguity for m in non_med_markers) else "uncertain"
        rej_msg = (
            NON_MEDICAL_REJECTION_MESSAGE
            if doc_status == "non_medical"
            else UNCERTAIN_DOCUMENT_MESSAGE
        )
        return ReportExplanationResponse(
            explanation_record_id=record_meta.id if record_meta else None,
            report_id=generated.report_id,
            patient_id=generated.patient_id,
            language=generated.language,
            explanation_version=generated.explanation_version,
            knowledge_base_version=generated.knowledge_base_version,
            knowledge_base_sources=kb_meta.sources,
            generated_at=datetime.now(timezone.utc),
            source_measurement_ids=[],
            disclaimer=generated.disclaimer,
            overall_overview=rej_msg,
            important_measurements=[],
            values_outside_reference_range=[],
            terminology_explanations=[],
            possible_general_significance=[],
            historical_changes_summary=[],
            suggested_next_steps=[],
            doctor_consultation_guidance="",
            urgent_care_notice=None,
            translation_provider_used=generated.translation_provider_used,
            translation_fallback_used=False,
            safety_check_passed=True,
            report_category="unknown",
            report_subtype="unknown",
            report_category_label=CATEGORY_DISPLAY_LABELS.get("unknown", "Unknown / Unsupported Document"),
            report_subtype_label=SUBTYPE_DISPLAY_LABELS.get("unknown", "Unknown / Unsupported"),
            report_date_text=None,
            structured_document=None,
            radiology_summary=None,
            full_explanation=None,
            is_supported_medical_report=False,
            document_status=doc_status,
            rejection_message=rej_msg,
        )

    raw_text = _load_full_report_raw_text(db, report)
    subtype_label = SUBTYPE_DISPLAY_LABELS.get(sub, sub.replace("_", " ").title())
    lab_results = [
        {
            "standard_name": item.standard_name,
            "english_name": item.english_name,
            "recorded_value_text": item.recorded_value_text,
            "recorded_unit": item.recorded_unit,
            "printed_reference_range": item.printed_reference_range,
            "range_status": item.range_status,
            "is_uncertain_ocr": item.is_uncertain_ocr,
            "patient_confirmed": item.patient_confirmed,
            "what_it_measures": item.what_it_measures,
            "recorded_value_explanation": item.recorded_value_explanation,
            "reference_range_explanation": item.reference_range_explanation,
            "range_status_explanation": item.range_status_explanation,
            "general_significance": item.general_significance,
            "single_abnormal_precaution": item.single_abnormal_precaution,
            "consultation_guidance": item.consultation_guidance,
        }
        for item in generated.terminology_explanations
    ]
    report_date = rep_date or next(
        (item.test_date for item in generated.terminology_explanations if item.test_date),
        None,
    )
    full_exp = build_seven_section_report_summary(
        raw_text=raw_text,
        category=cat,
        subtype_label=subtype_label,
        language=generated.language,
        lab_results=lab_results,
        structured_document=structured_doc,
        radiology_summary=rad_summary,
        report_date=report_date,
        possible_general_significance=(
            generated.possible_general_significance if cat == "laboratory" else []
        ),
        suggested_next_steps=generated.suggested_next_steps,
        doctor_consultation_guidance=generated.doctor_consultation_guidance,
        urgent_care_notice=generated.urgent_care_notice,
    )

    overview = generated.overall_overview
    next_steps = list(generated.suggested_next_steps)
    if full_exp.get("section_1_summary"):
        overview = full_exp["section_1_summary"]
    if cat == "radiology" and rad_summary:
        overview = rad_summary["overview"]
        next_steps = rad_summary["suggested_next_steps"]

    return ReportExplanationResponse(
        explanation_record_id=record_meta.id if record_meta else None,
        report_id=generated.report_id,
        patient_id=generated.patient_id,
        language=generated.language,
        explanation_version=generated.explanation_version,
        knowledge_base_version=generated.knowledge_base_version,
        knowledge_base_sources=kb_meta.sources,
        generated_at=datetime.now(timezone.utc),
        source_measurement_ids=generated.source_measurement_ids,
        disclaimer=generated.disclaimer,
        overall_overview=overview,
        important_measurements=generated.important_measurements if cat == "laboratory" else [],
        values_outside_reference_range=generated.outside_reference_items if cat == "laboratory" else [],
        terminology_explanations=[
            ParameterExplanationDTO.model_validate(item)
            for item in generated.terminology_explanations
        ] if cat == "laboratory" else [],
        possible_general_significance=generated.possible_general_significance if cat == "laboratory" else [],
        historical_changes_summary=generated.historical_changes_summary if cat == "laboratory" else [],
        suggested_next_steps=next_steps,
        doctor_consultation_guidance=generated.doctor_consultation_guidance,
        urgent_care_notice=generated.urgent_care_notice,
        translation_provider_used=generated.translation_provider_used,
        translation_fallback_used=generated.translation_fallback_used,
        safety_check_passed=generated.safety_check_passed,
        report_category=cat,
        report_subtype=sub,
        report_category_label=CATEGORY_DISPLAY_LABELS.get(cat, cat),
        report_subtype_label=SUBTYPE_DISPLAY_LABELS.get(sub, sub),
        report_date_text=rep_date,
        structured_document=structured_doc,
        radiology_summary=rad_summary,
        full_explanation=full_exp,
    )


@router.post("/{report_id}/explanation", response_model=ReportExplanationResponse)
def generate_report_explanation_endpoint(
    response: Response,
    report_id: uuid.UUID,
    language: Optional[str] = Query(default=None),
    payload: Optional[ExplanationGenerateRequest] = Body(default=None),
    current_user: User = Depends(get_current_user),
    patient_profile: PatientProfile = Depends(get_current_patient_profile),
    db: Session = Depends(get_db),
) -> ReportExplanationResponse:
    """
    Generate and record a patient-friendly multilingual report explanation in English (en),
    Kannada (kn), or Hindi (hi) for an owned medical report.
    """
    response.headers["Cache-Control"] = "no-store"
    lang_raw = (payload.language if payload and payload.language else None) or language
    resolved_lang = _resolve_requested_language(lang_raw, patient_profile)
    allow_ext = payload.allow_external_translation if payload else False

    try:
        generated, rec_meta, _rep = build_and_persist_report_explanation(
            db,
            current_user=current_user,
            own_profile=patient_profile,
            report_id=report_id,
            language=resolved_lang,
            persist_metadata=True,
            allow_external_translation=allow_ext,
        )
    except HTTPException as exc:
        if exc.status_code == status.HTTP_403_FORBIDDEN:
            record_audit_log(
                db,
                actor_user_id=current_user.id,
                action="report_explanation_generate_denied",
                resource_type="reports",
                resource_id=report_id,
                outcome="denied",
            )
        raise

    record_audit_log(
        db,
        actor_user_id=current_user.id,
        action="report_explanation_generated",
        resource_type="report_explanations",
        resource_id=rec_meta.id if rec_meta else report_id,
        outcome="success",
    )
    resp = _to_response(generated, rec_meta, db, _rep, current_user.id)
    if resp.is_supported_medical_report:
        saved_meta = persist_full_explanation_payload(
            db,
            current_user=current_user,
            own_profile=patient_profile,
            report=_rep,
            record_meta=rec_meta,
            language=resolved_lang,
            response_dict=resp.model_dump(mode="json"),
        )
        if saved_meta is not None:
            resp.explanation_record_id = saved_meta.id
            resp.generated_at = saved_meta.generated_at
    return resp


@router.get("/{report_id}/explanation", response_model=ReportExplanationResponse)
def get_report_explanation_endpoint(
    response: Response,
    report_id: uuid.UUID,
    language: Optional[str] = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ReportExplanationResponse:
    """
    Retrieve multilingual report explanation (?language=en|kn|hi) for the owning patient
    or an authorized user with active 'read_reports' or 'full' sharing consent.
    """
    response.headers["Cache-Control"] = "no-store"
    own_profile = _get_optional_patient_profile(db, current_user)
    resolved_lang = _resolve_requested_language(language, own_profile)

    persisted = load_persisted_explanation_json(
        db,
        current_user=current_user,
        own_profile=own_profile,
        report_id=report_id,
        language=resolved_lang,
    )
    if persisted is not None:
        rec_meta, payload_dict, _rep = persisted
        record_audit_log(
            db,
            actor_user_id=current_user.id,
            action="report_explanation_viewed",
            resource_type="report_explanations",
            resource_id=rec_meta.id,
            outcome="success",
        )
        payload_dict["explanation_record_id"] = str(rec_meta.id)
        return ReportExplanationResponse.model_validate(payload_dict)

    try:
        generated, rec_meta, _rep = build_and_persist_report_explanation(
            db,
            current_user=current_user,
            own_profile=own_profile,
            report_id=report_id,
            language=resolved_lang,
            persist_metadata=False,
        )
    except HTTPException as exc:
        if exc.status_code == status.HTTP_403_FORBIDDEN:
            record_audit_log(
                db,
                actor_user_id=current_user.id,
                action="report_explanation_view_denied",
                resource_type="reports",
                resource_id=report_id,
                outcome="denied",
            )
        raise

    record_audit_log(
        db,
        actor_user_id=current_user.id,
        action="report_explanation_viewed",
        resource_type="report_explanations",
        resource_id=rec_meta.id if rec_meta else report_id,
        outcome="success",
    )
    resp = _to_response(generated, rec_meta, db, _rep, current_user.id)
    if resp.is_supported_medical_report:
        saved_meta = persist_full_explanation_payload(
            db,
            current_user=current_user,
            own_profile=own_profile,
            report=_rep,
            record_meta=rec_meta,
            language=resolved_lang,
            response_dict=resp.model_dump(mode="json"),
        )
        if saved_meta is not None:
            resp.explanation_record_id = saved_meta.id
            resp.generated_at = saved_meta.generated_at
    return resp
