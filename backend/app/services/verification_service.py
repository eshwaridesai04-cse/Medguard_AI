import json
import logging
import uuid
from datetime import datetime, timezone
from typing import Any, Optional

from fastapi import HTTPException, status
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.ai.data_validation import (
    MedicalMeasurementInput,
    validate_and_normalize_measurements,
)
from app.ai.duplicate_detection import detect_patient_duplicates
from app.ai.ml_pipeline import build_anomaly_feature_vector, run_advisory_ml_inference
from app.ai.verification_rules import (
    RULE_MANIFEST,
    RULE_VERSION_TAG,
    VerificationFinding,
    extract_document_context_from_text,
    inspect_document_integrity,
    run_consistency_rules,
)
from app.database.connection import set_rls_user_context
from app.models.measurement import Measurement
from app.models.patient_profile import PatientProfile
from app.models.report import Report, ReportExtraction
from app.models.user import User
from app.models.verification import (
    DocumentFingerprint,
    VerificationEvidence,
    VerificationResult,
    VerificationRuleVersion,
)
from app.schemas.verification import ManualReviewRequest, VerifyReportRequest
from app.services.encryption_service import (
    DecryptionIntegrityError,
    EncryptionConfigurationError,
    decrypt_stored_text_payload,
)
from app.services.report_service import decrypt_report_for_authorized_user, get_authorized_report

logger = logging.getLogger("medguard.verification")

SUPPORTED_VERIFICATION_STATUSES = {
    "NO_ISSUE_DETECTED_IN_AVAILABLE_CHECKS",
    "POSSIBLE_INCONSISTENCY",
    "DUPLICATE_DETECTED",
    "NEEDS_MANUAL_REVIEW",
    "VERIFIED_AGAINST_TRUSTED_SOURCE",
}


def _ensure_active_rule_version(db: Session) -> VerificationRuleVersion:
    existing = db.execute(
        select(VerificationRuleVersion).where(
            VerificationRuleVersion.version_tag == RULE_VERSION_TAG
        )
    ).scalar_one_or_none()
    if existing is not None:
        return existing

    rv = VerificationRuleVersion(
        version_tag=RULE_VERSION_TAG,
        description="Phase 6 deterministic consistency, duplicate, and integrity rule suite.",
        rules_manifest_json=RULE_MANIFEST,
        is_active=True,
    )
    db.add(rv)
    db.flush()
    return rv


def verify_owned_report(
    db: Session,
    *,
    current_user: User,
    patient_profile: PatientProfile,
    report: Report,
    request_payload: Optional[VerifyReportRequest] = None,
) -> VerificationResult:
    """
    Execute complete Phase 6 verification pipeline on an owned report:
      1. Decrypt original file & stored OCR extraction (if processed).
      2. Part 1: Validate & normalize measurements.
      3. Part 2: Exact SHA-256 duplicate & perceptual similarity detection.
      4. Part 3: Rule-based consistency verification.
      5. Part 4: Document modification/integrity indicators & optional trusted-source check.
      6. Part 5: Advisory ML inference (only if trained model exists).
      7. Part 6: Aggregate responsible verification status with full evidence trail.
    """
    set_rls_user_context(db, current_user.id)
    file_bytes = decrypt_report_for_authorized_user(report)

    # Load latest extraction metadata & OCR page texts if available
    extraction = (
        db.execute(
            select(ReportExtraction)
            .where(ReportExtraction.report_id == report.id)
            .order_by(ReportExtraction.extraction_timestamp.desc())
        )
        .scalars()
        .first()
    )

    page_texts: list[str] = []
    ocr_confidences: list[float] = []
    if extraction and extraction.extraction_status != "failed" and not extraction.extracted_text_storage_key.startswith("failed_"):
        try:
            raw_json = decrypt_stored_text_payload(
                storage_key=extraction.extracted_text_storage_key,
                encryption_nonce=extraction.extracted_text_nonce,
                encryption_tag=extraction.extracted_text_tag,
                extraction_id=extraction.id,
                report_id=report.id,
                expected_checksum=extraction.extracted_text_checksum,
            )
            parsed_ext = json.loads(raw_json)
            for p in parsed_ext.get("pages", []):
                page_texts.append(str(p.get("text") or ""))
                if p.get("confidence") is not None:
                    ocr_confidences.append(float(p["confidence"]))
        except (DecryptionIntegrityError, EncryptionConfigurationError, json.JSONDecodeError):
            page_texts = []

    measurements = list(
        db.execute(
            select(Measurement)
            .where(Measurement.report_id == report.id, Measurement.patient_id == patient_profile.id)
            .order_by(Measurement.page_number.asc(), Measurement.created_at.asc())
        )
        .scalars()
        .all()
    )

    ocr_avg_conf = (
        extraction.average_confidence
        if extraction and extraction.average_confidence is not None
        else (round(sum(ocr_confidences) / len(ocr_confidences), 2) if ocr_confidences else None)
    )
    doc_ctx = extract_document_context_from_text(
        report_id=report.id,
        patient_id=patient_profile.id,
        mime_type=report.mime_type,
        page_texts=page_texts,
        ocr_average_confidence=ocr_avg_conf,
    )

    # Part 1: Data validation & normalization
    validation_inputs = [
        MedicalMeasurementInput(
            patient_id=patient_profile.id,
            report_id=report.id,
            laboratory_name=doc_ctx.laboratory_name,
            report_type=None,
            test_name=m.test_name,
            measured_value=m.numerical_value if m.numerical_value is not None else m.original_value_text,
            unit=m.unit,
            printed_reference_range=m.reference_range_text,
            reference_min=m.reference_min,
            reference_max=m.reference_max,
            test_date=m.measured_at,
            ocr_confidence=m.extraction_confidence,
            source_page=m.page_number,
        )
        for m in measurements
    ]
    val_summary = validate_and_normalize_measurements(
        validation_inputs,
        laboratory_name=doc_ctx.laboratory_name,
    )

    findings: list[VerificationFinding] = []

    # Part 2: Exact SHA-256 & perceptual similarity detection
    dup_res = detect_patient_duplicates(
        db,
        current_user_id=current_user.id,
        patient_id=patient_profile.id,
        report_id=report.id,
        file_bytes=file_bytes,
        mime_type=report.mime_type,
    )
    if dup_res.exact_duplicate_detected:
        findings.append(
            VerificationFinding(
                check_id="DUP-SHA256-001",
                check_type="duplicate",
                finding="Exact SHA-256 duplicate file detected",
                supporting_evidence=(
                    f"SHA-256 checksum matches {len(dup_res.exact_duplicate_report_ids)} earlier active report(s) "
                    f"owned by your account (matched IDs: {', '.join(str(x) for x in dup_res.exact_duplicate_report_ids)})."
                ),
                severity="warning",
                confidence=1.0,
                recommended_action="Confirm whether you intended to upload a duplicate copy of this report.",
            )
        )
    if dup_res.possible_similar_detected:
        top_match = max(dup_res.similar_matches, key=lambda m: m.similarity_score)
        findings.append(
            VerificationFinding(
                check_id="DUP-PHASH-002",
                check_type="duplicate",
                finding="Visually similar document detected (not proof of duplication alone)",
                supporting_evidence=(
                    f"Perceptual hash similarity {top_match.similarity_score:.2f} (Hamming distance={top_match.hamming_distance}) "
                    f"with report {top_match.matched_report_id}."
                ),
                severity="info",
                confidence=top_match.similarity_score,
                recommended_action="Review whether this is a re-scan or a different visit using the same lab template.",
            )
        )

    # Part 3: Modular consistency verification rules
    if not measurements:
        findings.append(
            VerificationFinding(
                check_id="CONSISTENCY-000",
                check_type="consistency",
                finding="No extracted structured measurements available",
                supporting_evidence=(
                    "Report has no extracted clinical measurements yet (run OCR processing or upload a clearer report)."
                ),
                severity="warning",
                confidence=None,
                recommended_action="Run POST /api/reports/{report_id}/process or perform manual review.",
            )
        )
    else:
        findings.extend(run_consistency_rules(doc_ctx, val_summary))

    # Part 4: Cautious document integrity & modification indicator checks
    integrity = inspect_document_integrity(
        file_bytes=file_bytes,
        mime_type=report.mime_type,
        ctx=doc_ctx,
    )
    findings.extend(integrity.findings)

    # Authoritative trusted-source comparison (when provided)
    trusted_verified = False
    trusted_conflict = False
    if request_payload and request_payload.trusted_reference_checksum:
        expected_sum = request_payload.trusted_reference_checksum.strip().lower()
        src_label = request_payload.trusted_source_name or "authoritative digital issuer"
        if expected_sum == report.file_checksum.lower():
            trusted_verified = True
            integrity.authenticity_status_note = f"Matched authoritative SHA-256 checksum from {src_label}."
            findings.append(
                VerificationFinding(
                    check_id="TRUSTED-SOURCE-001",
                    check_type="trusted_source",
                    finding=f"Cryptographic checksum matched authoritative source ({src_label})",
                    supporting_evidence=f"SHA-256 matched authoritative record ({expected_sum[:16]}...).",
                    severity="info",
                    confidence=1.0,
                    recommended_action="No further authenticity action required.",
                )
            )
        else:
            trusted_conflict = True
            integrity.authenticity_status_note = f"Checksum mismatch against authoritative record from {src_label}."
            findings.append(
                VerificationFinding(
                    check_id="TRUSTED-SOURCE-002",
                    check_type="trusted_source",
                    finding=f"Checksum mismatch against authoritative source ({src_label})",
                    supporting_evidence="Uploaded file SHA-256 differs from the provided authoritative digital checksum.",
                    severity="high",
                    confidence=1.0,
                    recommended_action="Compare directly against the original digital file from your laboratory.",
                )
            )

    # Part 5: Advisory ML inference (strictly only if active trained model exists)
    missing_unit_count = sum(1 for it in val_summary.normalized_items if "unit" in it.missing_fields)
    missing_ref_count = sum(1 for it in val_summary.normalized_items if "printed_reference_range" in it.missing_fields)
    anomaly_features = build_anomaly_feature_vector(
        measurement_count=len(measurements),
        missing_unit_count=missing_unit_count,
        missing_ref_count=missing_ref_count,
        invalid_date_count=len(val_summary.invalid_dates),
        duplicate_param_count=len(val_summary.duplicate_parameters_within_report),
        ocr_confidences=ocr_confidences,
    )
    ml_output = run_advisory_ml_inference(
        db,
        report_text="\n".join(page_texts),
        anomaly_features=anomaly_features,
    )
    if ml_output["anomaly_detection"].get("is_anomaly") is True:
        findings.append(
            VerificationFinding(
                check_id="ML-ANOMALY-001",
                check_type="ml_advisory",
                finding="Experimental Isolation Forest flagged unusual structural pattern (advisory only)",
                supporting_evidence=f"Score={ml_output['anomaly_detection']['score']}; ML scores never independently establish fraud.",
                severity="info",
                confidence=None,
                recommended_action="Review extracted measurements if needed.",
            )
        )

    # Part 6: Responsible status aggregation (never returns fake/real verdict)
    has_high_consistency = any(
        f.check_type in {"consistency", "trusted_source"} and f.severity == "high"
        for f in findings
    )
    has_ocr_uncertainty = any(f.check_id == "CONSISTENCY-009" for f in findings)
    has_manual_item = any(it.needs_manual_review for it in val_summary.normalized_items)
    has_warning = any(f.severity == "warning" for f in findings)

    if dup_res.exact_duplicate_detected:
        final_status = "DUPLICATE_DETECTED"
        explanation = (
            "Exact SHA-256 duplicate detected within your uploaded reports. "
            "No authenticity verdict is inferred from duplication."
        )
        manual_review_status = "pending"
    elif trusted_conflict or has_high_consistency:
        final_status = "POSSIBLE_INCONSISTENCY"
        explanation = (
            "One or more logical, date, identifier, or authoritative-checksum inconsistencies were detected. "
            "Please review the supporting evidence against your printed laboratory report."
        )
        manual_review_status = "pending"
    elif trusted_verified and not has_warning and not has_ocr_uncertainty:
        final_status = "VERIFIED_AGAINST_TRUSTED_SOURCE"
        explanation = (
            "Document checksum matched the authoritative source and available consistency/integrity checks passed."
        )
        manual_review_status = "not_required"
    elif (
        not measurements
        or has_ocr_uncertainty
        or has_manual_item
        or dup_res.possible_similar_detected
        or bool(integrity.metadata_inconsistencies)
        or bool(integrity.technical_integrity_indicators)
        or has_warning
    ):
        final_status = "NEEDS_MANUAL_REVIEW"
        explanation = (
            "Available automated checks detected missing fields, OCR uncertainty, visual similarity, "
            "or metadata indicators requiring manual review. Abnormal clinical values never imply manipulation."
        )
        manual_review_status = "pending"
    else:
        final_status = "NO_ISSUE_DETECTED_IN_AVAILABLE_CHECKS"
        explanation = (
            "All available duplicate, consistency, and technical integrity checks passed. "
            "Note: Document authenticity cannot be guaranteed without an authoritative digital signature or lab record."
        )
        manual_review_status = "not_required"

    assert final_status in SUPPORTED_VERIFICATION_STATUSES

    # Persist DocumentFingerprint + VerificationResult + VerificationEvidence under RLS
    rule_ver = _ensure_active_rule_version(db)

    existing_fp = db.execute(
        select(DocumentFingerprint).where(DocumentFingerprint.report_id == report.id)
    ).scalar_one_or_none()
    if existing_fp is None:
        db.add(
            DocumentFingerprint(
                report_id=report.id,
                patient_id=patient_profile.id,
                sha256_hash=dup_res.sha256_hash,
                perceptual_hash=dup_res.perceptual_hash,
                page_hashes_json=dup_res.page_hashes,
            )
        )
    else:
        existing_fp.sha256_hash = dup_res.sha256_hash
        existing_fp.perceptual_hash = dup_res.perceptual_hash
        existing_fp.page_hashes_json = dup_res.page_hashes

    existing_ver = db.execute(
        select(VerificationResult).where(VerificationResult.report_id == report.id)
    ).scalar_one_or_none()
    if existing_ver is not None:
        db.execute(
            delete(VerificationEvidence).where(VerificationEvidence.verification_id == existing_ver.id)
        )
        ver_row = existing_ver
    else:
        ver_row = VerificationResult(report_id=report.id)
        db.add(ver_row)

    ver_row.rule_version_id = rule_ver.id
    ver_row.verification_status = final_status
    ver_row.duplicate_detected = dup_res.exact_duplicate_detected
    ver_row.inconsistency_detected = bool(trusted_conflict or has_high_consistency)
    ver_row.modification_indicators = {
        "technical_integrity_indicators": integrity.technical_integrity_indicators,
        "metadata_inconsistencies": integrity.metadata_inconsistencies,
        "digital_signature_status": integrity.digital_signature_status,
        "authenticity_status_note": integrity.authenticity_status_note,
        "similar_document_matches": [
            {
                "matched_report_id": str(m.matched_report_id),
                "similarity_score": m.similarity_score,
                "hamming_distance": m.hamming_distance,
            }
            for m in dup_res.similar_matches
        ],
        "ml_advisory": ml_output,
    }
    ver_row.explanation = explanation
    ver_row.confidence = ocr_avg_conf
    ver_row.manual_review_status = manual_review_status
    db.flush()

    if not findings:
        findings.append(
            VerificationFinding(
                check_id="SUMMARY-001",
                check_type="consistency",
                finding="No issues flagged by available deterministic checks",
                supporting_evidence="All executed checks passed; authenticity remains unverified without trusted source.",
                severity="info",
                confidence=ocr_avg_conf,
                recommended_action="Consult a qualified clinician for clinical interpretation.",
            )
        )

    for f in findings:
        db.add(
            VerificationEvidence(
                verification_id=ver_row.id,
                check_id=f.check_id,
                check_type=f.check_type,
                finding=f.finding[:255],
                supporting_evidence=f.supporting_evidence,
                severity=f.severity,
                confidence=f.confidence,
                recommended_action=f.recommended_action[:255] if f.recommended_action else None,
            )
        )

    report.verification_status = final_status
    report.processing_status = "verified"
    db.commit()

    set_rls_user_context(db, current_user.id)
    db.refresh(ver_row)
    _ = ver_row.evidence_items
    logger.info(
        "Verification completed (report_id=%s, status=%s, findings=%d)",
        report.id,
        final_status,
        len(findings),
    )
    return ver_row


def get_authorized_verification_result(
    db: Session,
    *,
    current_user: User,
    own_profile: Optional[PatientProfile],
    report_id: uuid.UUID,
) -> VerificationResult:
    """Fetch VerificationResult + evidence for owner or active read_reports/full consent."""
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
    ver = db.execute(
        select(VerificationResult).where(VerificationResult.report_id == report.id)
    ).scalar_one_or_none()
    if ver is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Verification has not been run on this report yet.",
        )
    _ = ver.evidence_items
    return ver


def submit_manual_verification_review(
    db: Session,
    *,
    current_user: User,
    patient_profile: PatientProfile,
    report: Report,
    payload: ManualReviewRequest,
) -> VerificationResult:
    """Allow the owning patient to record a manual review decision and notes."""
    set_rls_user_context(db, current_user.id)
    ver = db.execute(
        select(VerificationResult).where(VerificationResult.report_id == report.id)
    ).scalar_one_or_none()
    if ver is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Run POST /api/reports/{report_id}/verify before submitting manual review.",
        )

    ver.manual_review_status = payload.review_decision
    ver.manual_review_notes = payload.notes.strip()
    ver.reviewed_by_user_id = current_user.id
    ver.reviewed_at = datetime.now(timezone.utc)

    db.add(
        VerificationEvidence(
            verification_id=ver.id,
            check_id="MANUAL-REVIEW-001",
            check_type="manual_review",
            finding=f"Manual review recorded: {payload.review_decision}",
            supporting_evidence="Patient/owner submitted manual verification review.",
            severity="info",
            confidence=None,
            recommended_action="Archived with report verification trail.",
        )
    )
    db.commit()
    set_rls_user_context(db, current_user.id)
    db.refresh(ver)
    _ = ver.evidence_items
    return ver
