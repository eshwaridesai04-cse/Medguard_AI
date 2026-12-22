import re
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Optional

import cv2
import numpy as np
import pymupdf

from app.ai.data_validation import (
    ReportValidationSummary,
    parse_and_validate_date,
)
from app.core.config import get_settings

RULE_VERSION_TAG = "rules-v1.0.0"

RULE_MANIFEST: dict[str, Any] = {
    "version": RULE_VERSION_TAG,
    "rules": [
        "CONSISTENCY-001: Missing patient or laboratory metadata",
        "CONSISTENCY-002: Missing test names",
        "CONSISTENCY-003: Missing measurement units",
        "CONSISTENCY-004: Missing printed reference ranges",
        "CONSISTENCY-005: Invalid numerical formatting",
        "CONSISTENCY-006: Conflicting duplicate parameter entries",
        "CONSISTENCY-007: Inconsistent or invalid dates",
        "CONSISTENCY-008: Inconsistent units across entries",
        "CONSISTENCY-009: OCR extraction uncertainty",
        "CONSISTENCY-010: Repeated or conflicting report identifiers",
        "INTEGRITY-001: PDF metadata & producer inspection",
        "INTEGRITY-002: PDF structural & signature inspection",
        "INTEGRITY-003: Repeated content / page duplication",
        "INTEGRITY-004: Image-region variance / artifact inspection",
        "INTEGRITY-005: Digital signature presence check",
    ],
}


@dataclass(frozen=True)
class VerificationFinding:
    check_id: str
    check_type: str  # consistency | integrity | duplicate | trusted_source | ml_advisory
    finding: str
    supporting_evidence: str
    severity: str  # info | warning | high
    confidence: Optional[float]
    recommended_action: str


@dataclass
class IntegrityAssessment:
    technical_integrity_indicators: list[str] = field(default_factory=list)
    metadata_inconsistencies: list[str] = field(default_factory=list)
    digital_signature_status: str = "no_digital_signature_present"
    authenticity_status_note: str = "Unverified document authenticity (no authoritative trusted record compared)."
    findings: list[VerificationFinding] = field(default_factory=list)


@dataclass(frozen=True)
class DocumentMetadataContext:
    report_id: uuid.UUID
    patient_id: uuid.UUID
    mime_type: str
    patient_name_present: bool
    laboratory_name: Optional[str]
    printed_report_identifiers: list[str] = field(default_factory=list)
    printed_dates: list[str] = field(default_factory=list)
    ocr_page_texts: list[str] = field(default_factory=list)
    ocr_average_confidence: Optional[float] = None


def extract_document_context_from_text(
    *,
    report_id: uuid.UUID,
    patient_id: uuid.UUID,
    mime_type: str,
    page_texts: list[str],
    ocr_average_confidence: Optional[float],
) -> DocumentMetadataContext:
    """Extract non-sensitive structural cues from decrypted OCR text for rule checks."""
    joined = "\n".join(page_texts)
    lines = [ln.strip() for ln in joined.splitlines() if ln.strip()]

    lab_name: Optional[str] = None
    patient_present = False
    report_ids: list[str] = []
    dates: list[str] = []

    for ln in lines[:35]:
        low = ln.lower()
        if not lab_name and any(
            kw in low for kw in ("diagnostic", "laboratory", "labs", "pathology", "hospital", "clinic", "medical center")
        ):
            lab_name = ln[:120]
        if re.search(r"\b(?:patient\s*name|patient|name)\s*[:\-]\s*[A-Za-z]", ln, re.IGNORECASE):
            patient_present = True
        for m_id in re.finditer(
            r"\b(?:report\s*id|record\s*id|lab\s*ref|accession\s*no|sample\s*id)\s*[:\-#]*\s*([A-Z0-9\-]{4,40})",
            ln,
            re.IGNORECASE,
        ):
            val = m_id.group(1).strip().upper()
            if val not in report_ids:
                report_ids.append(val)
        for m_dt in re.finditer(r"\b(\d{4}[-/]\d{2}[-/]\d{2}|\d{2}[-/]\d{2}[-/]\d{4})\b", ln):
            iso, ok = parse_and_validate_date(m_dt.group(1))
            if iso and iso not in dates:
                dates.append(iso)

    return DocumentMetadataContext(
        report_id=report_id,
        patient_id=patient_id,
        mime_type=mime_type,
        patient_name_present=patient_present,
        laboratory_name=lab_name,
        printed_report_identifiers=report_ids,
        printed_dates=dates,
        ocr_page_texts=page_texts,
        ocr_average_confidence=ocr_average_confidence,
    )


# --- Part 3: Modular Rule Functions (each rule is an independent function) ---

def rule_check_missing_metadata(ctx: DocumentMetadataContext) -> list[VerificationFinding]:
    missing = []
    if not ctx.patient_name_present:
        missing.append("patient metadata on document")
    if not ctx.laboratory_name:
        missing.append("laboratory header")
    if not missing:
        return []
    return [
        VerificationFinding(
            check_id="CONSISTENCY-001",
            check_type="consistency",
            finding="Missing patient or laboratory metadata",
            supporting_evidence=f"Could not detect: {', '.join(missing)}.",
            severity="warning",
            confidence=None,
            recommended_action="Verify header details against the original printed laboratory report.",
        )
    ]


def rule_check_missing_test_names(summary: ReportValidationSummary) -> list[VerificationFinding]:
    count = sum(1 for item in summary.normalized_items if "test_name" in item.missing_fields)
    if count == 0:
        return []
    return [
        VerificationFinding(
            check_id="CONSISTENCY-002",
            check_type="consistency",
            finding="Missing test names in extracted entries",
            supporting_evidence=f"{count} extracted entry(s) lacked a recognized test name.",
            severity="warning",
            confidence=None,
            recommended_action="Review and label missing test names manually.",
        )
    ]


def rule_check_missing_units(summary: ReportValidationSummary) -> list[VerificationFinding]:
    missing_units = [
        item.normalized_test_name or "unknown"
        for item in summary.normalized_items
        if "unit" in item.missing_fields
    ]
    if not missing_units:
        return []
    return [
        VerificationFinding(
            check_id="CONSISTENCY-003",
            check_type="consistency",
            finding="Missing measurement units",
            supporting_evidence=f"Units were not detected for: {', '.join(missing_units)}.",
            severity="warning",
            confidence=None,
            recommended_action="Confirm units manually against the printed report; system never guesses units.",
        )
    ]


def rule_check_missing_reference_ranges(summary: ReportValidationSummary) -> list[VerificationFinding]:
    missing_refs = [
        item.normalized_test_name or "unknown"
        for item in summary.normalized_items
        if "printed_reference_range" in item.missing_fields
    ]
    if not missing_refs:
        return []
    return [
        VerificationFinding(
            check_id="CONSISTENCY-004",
            check_type="consistency",
            finding="Missing printed laboratory reference ranges",
            supporting_evidence=f"Printed reference ranges not detected for: {', '.join(missing_refs)}.",
            severity="info",
            confidence=None,
            recommended_action="Check the printed report for lab-specific ranges if needed.",
        )
    ]


def rule_check_invalid_numerical_formatting(summary: ReportValidationSummary) -> list[VerificationFinding]:
    bad_nums = [
        f"{item.normalized_test_name or 'entry'} ('{item.original_value_text}')"
        for item in summary.normalized_items
        if item.normalized_value is None and item.original_value_text
    ]
    if not bad_nums:
        return []
    return [
        VerificationFinding(
            check_id="CONSISTENCY-005",
            check_type="consistency",
            finding="Invalid or non-numeric measurement formatting",
            supporting_evidence=f"Could not parse numeric values for: {', '.join(bad_nums)}.",
            severity="warning",
            confidence=None,
            recommended_action="Inspect the report image and confirm the numeric reading.",
        )
    ]


def rule_check_conflicting_duplicate_parameters(summary: ReportValidationSummary) -> list[VerificationFinding]:
    if not summary.duplicate_parameters_within_report:
        return []

    findings: list[VerificationFinding] = []
    for dup_name in summary.duplicate_parameters_within_report:
        matches = [
            it for it in summary.normalized_items if it.normalized_test_name == dup_name
        ]
        vals = {it.normalized_value for it in matches if it.normalized_value is not None}
        if len(vals) > 1:
            findings.append(
                VerificationFinding(
                    check_id="CONSISTENCY-006",
                    check_type="consistency",
                    finding=f"Conflicting duplicate entries for {dup_name}",
                    supporting_evidence=f"Parameter '{dup_name}' appears {len(matches)} times with conflicting values: {sorted(vals)}.",
                    severity="high",
                    confidence=0.9,
                    recommended_action="Inspect all pages for conflicting or misread values.",
                )
            )
        else:
            findings.append(
                VerificationFinding(
                    check_id="CONSISTENCY-006",
                    check_type="consistency",
                    finding=f"Repeated parameter entry for {dup_name}",
                    supporting_evidence=f"Parameter '{dup_name}' appears {len(matches)} times with matching values.",
                    severity="info",
                    confidence=0.85,
                    recommended_action="Confirm whether the repeated line reflects multi-page summary printing.",
                )
            )
    return findings


def rule_check_inconsistent_dates(
    ctx: DocumentMetadataContext,
    summary: ReportValidationSummary,
) -> list[VerificationFinding]:
    findings: list[VerificationFinding] = []
    if summary.invalid_dates:
        findings.append(
            VerificationFinding(
                check_id="CONSISTENCY-007",
                check_type="consistency",
                finding="Invalid or future test date detected",
                supporting_evidence="; ".join(summary.invalid_dates),
                severity="high",
                confidence=0.95,
                recommended_action="Verify sample collection and report issue dates on the original document.",
            )
        )
    if len(ctx.printed_dates) > 2:
        findings.append(
            VerificationFinding(
                check_id="CONSISTENCY-007B",
                check_type="consistency",
                finding="Multiple distinct dates printed in document header",
                supporting_evidence=f"Detected {len(ctx.printed_dates)} distinct dates ({', '.join(ctx.printed_dates[:4])}).",
                severity="info",
                confidence=None,
                recommended_action="Confirm which date corresponds to sample collection vs printing.",
            )
        )
    return findings


def rule_check_inconsistent_units(summary: ReportValidationSummary) -> list[VerificationFinding]:
    unrecognized = [
        f"{item.normalized_test_name or 'entry'}: '{item.original_unit}'"
        for item in summary.normalized_items
        if any("Unrecognized unit" in issue for issue in item.validation_issues)
    ]
    by_param_units: dict[str, set[str]] = {}
    for item in summary.normalized_items:
        if item.normalized_test_name and item.normalized_unit:
            by_param_units.setdefault(item.normalized_test_name, set()).add(item.normalized_unit)

    conflicting_units = [
        f"{name} ({', '.join(sorted(units))})"
        for name, units in by_param_units.items()
        if len(units) > 1
    ]

    findings: list[VerificationFinding] = []
    if unrecognized or conflicting_units:
        parts = []
        if unrecognized:
            parts.append(f"Unrecognized units: {', '.join(unrecognized)}")
        if conflicting_units:
            parts.append(f"Conflicting units within report: {', '.join(conflicting_units)}")
        findings.append(
            VerificationFinding(
                check_id="CONSISTENCY-008",
                check_type="consistency",
                finding="Inconsistent or unrecognized measurement units",
                supporting_evidence="; ".join(parts),
                severity="warning",
                confidence=0.85,
                recommended_action="Confirm measurement units against the laboratory printout.",
            )
        )
    return findings


def rule_check_ocr_uncertainty(
    ctx: DocumentMetadataContext,
    summary: ReportValidationSummary,
) -> list[VerificationFinding]:
    threshold = get_settings().OCR_LOW_CONFIDENCE_THRESHOLD
    low_page_conf = ctx.ocr_average_confidence is not None and ctx.ocr_average_confidence < threshold
    if not low_page_conf and not summary.low_ocr_confidence_items:
        return []
    return [
        VerificationFinding(
            check_id="CONSISTENCY-009",
            check_type="consistency",
            finding="OCR extraction uncertainty detected",
            supporting_evidence=(
                f"OCR average confidence={ctx.ocr_average_confidence}% (threshold={threshold}%); "
                f"uncertain parameters={len(summary.low_ocr_confidence_items)}."
            ),
            severity="warning",
            confidence=ctx.ocr_average_confidence,
            recommended_action="Manual review and confirmation of extracted values recommended.",
        )
    ]


def rule_check_conflicting_report_identifiers(ctx: DocumentMetadataContext) -> list[VerificationFinding]:
    if len(ctx.printed_report_identifiers) <= 1:
        return []
    return [
        VerificationFinding(
            check_id="CONSISTENCY-010",
            check_type="consistency",
            finding="Multiple conflicting report identifiers detected",
            supporting_evidence=f"Found multiple report/record IDs on document: {', '.join(ctx.printed_report_identifiers)}.",
            severity="high",
            confidence=0.85,
            recommended_action="Verify document pages were not mixed across different lab reports.",
        )
    ]


def run_consistency_rules(
    ctx: DocumentMetadataContext,
    summary: ReportValidationSummary,
) -> list[VerificationFinding]:
    """Execute all modular consistency rules and aggregate findings."""
    findings: list[VerificationFinding] = []
    findings.extend(rule_check_missing_metadata(ctx))
    findings.extend(rule_check_missing_test_names(summary))
    findings.extend(rule_check_missing_units(summary))
    findings.extend(rule_check_missing_reference_ranges(summary))
    findings.extend(rule_check_invalid_numerical_formatting(summary))
    findings.extend(rule_check_conflicting_duplicate_parameters(summary))
    findings.extend(rule_check_inconsistent_dates(ctx, summary))
    findings.extend(rule_check_inconsistent_units(summary))
    findings.extend(rule_check_ocr_uncertainty(ctx, summary))
    findings.extend(rule_check_conflicting_report_identifiers(ctx))
    return findings


# --- Part 4: Cautious Document Modification & Integrity Checks ---

_SUSPICIOUS_PRODUCERS = ("photoshop", "gimp", "canva", "illustrator", "mspaint", "paint.net", "snapseed")


def inspect_document_integrity(
    *,
    file_bytes: bytes,
    mime_type: str,
    ctx: DocumentMetadataContext,
) -> IntegrityAssessment:
    """
    Perform cautious technical integrity & metadata checks on decrypted document bytes.
    Clearly distinguishes metadata/technical indicators from proof of manipulation.
    """
    assessment = IntegrityAssessment()
    norm_mime = (mime_type or "").lower()

    # Check repeated OCR content across pages
    normalized_pages = [" ".join(t.lower().split()) for t in ctx.ocr_page_texts if t.strip()]
    if len(normalized_pages) > 1 and len(set(normalized_pages)) < len(normalized_pages):
        msg = "Duplicate text content detected across multiple pages of the same document."
        assessment.technical_integrity_indicators.append(msg)
        assessment.findings.append(
            VerificationFinding(
                check_id="INTEGRITY-003",
                check_type="integrity",
                finding="Repeated page content detected",
                supporting_evidence=msg,
                severity="warning",
                confidence=0.8,
                recommended_action="Inspect pages to confirm whether duplicate pages were scanned twice.",
            )
        )

    if norm_mime == "application/pdf":
        try:
            doc = pymupdf.open(stream=file_bytes, filetype="pdf")
            try:
                meta = doc.metadata or {}
                producer = str(meta.get("producer") or "")
                creator = str(meta.get("creator") or "")
                combined_tools = f"{producer} {creator}".lower()

                for tool in _SUSPICIOUS_PRODUCERS:
                    if tool in combined_tools:
                        msg = f"PDF metadata references graphics/image editing software ('{tool}')."
                        assessment.metadata_inconsistencies.append(msg)
                        assessment.findings.append(
                            VerificationFinding(
                                check_id="INTEGRITY-001",
                                check_type="integrity",
                                finding="Graphics/image editor in PDF metadata",
                                supporting_evidence=msg,
                                severity="warning",
                                confidence=0.75,
                                recommended_action="Verify against original laboratory PDF or trusted source.",
                            )
                        )
                        break

                creation_d = str(meta.get("creationDate") or "")
                mod_d = str(meta.get("modDate") or "")
                if creation_d and mod_d and creation_d != mod_d:
                    msg = "PDF modification timestamp differs from PDF creation timestamp."
                    assessment.metadata_inconsistencies.append(msg)
                    assessment.findings.append(
                        VerificationFinding(
                            check_id="INTEGRITY-001B",
                            check_type="integrity",
                            finding="PDF creationDate differs from modDate",
                            supporting_evidence=msg,
                            severity="info",
                            confidence=None,
                            recommended_action="Note: PDF re-saving by viewers can update modDate; not proof of tampering.",
                        )
                    )

                # Inspect cryptographic PDF digital signature widgets/fields
                has_sig = False
                for page in doc:
                    for widget in page.widgets() or []:
                        if getattr(widget, "field_type_string", "").lower() == "signature":
                            has_sig = True
                            break
                if has_sig:
                    assessment.digital_signature_status = "pdf_signature_field_present_unverified_ca"
                    assessment.findings.append(
                        VerificationFinding(
                            check_id="INTEGRITY-005",
                            check_type="integrity",
                            finding="PDF signature field present (certificate chain not externally verified)",
                            supporting_evidence="PDF contains a signature form field; no external lab CA trust store configured.",
                            severity="info",
                            confidence=None,
                            recommended_action="Cross-check with issuing laboratory when available.",
                        )
                    )
                else:
                    assessment.digital_signature_status = "no_digital_signature_present"
            finally:
                doc.close()
        except Exception as exc:
            msg = f"Unexpected PDF structure encountered during integrity inspection ({type(exc).__name__})."
            assessment.technical_integrity_indicators.append(msg)
            assessment.findings.append(
                VerificationFinding(
                    check_id="INTEGRITY-002",
                    check_type="integrity",
                    finding="Unexpected PDF document structure",
                    supporting_evidence=msg,
                    severity="warning",
                    confidence=None,
                    recommended_action="Request a clean original PDF from the laboratory.",
                )
            )
    elif norm_mime in {"image/jpeg", "image/jpg", "image/png"}:
        # Image-region local variance anomaly heuristic (cautious indicator only)
        arr = np.frombuffer(file_bytes, dtype=np.uint8)
        bgr = cv2.imdecode(arr, cv2.IMREAD_COLOR)
        if bgr is not None and bgr.size > 0:
            gray = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
            h, w = gray.shape[:2]
            if h >= 64 and w >= 64:
                # Compare 4x4 grid Laplacian variance distribution to spot extreme spliced sharp/blur patches
                patch_vars: list[float] = []
                step_h, step_w = max(h // 4, 16), max(w // 4, 16)
                for r in range(0, h - step_h + 1, step_h):
                    for c in range(0, w - step_w + 1, step_w):
                        patch = gray[r : r + step_h, c : c + step_w]
                        patch_vars.append(float(cv2.Laplacian(patch, cv2.CV_64F).var()))
                if len(patch_vars) >= 4:
                    med = float(np.median(patch_vars))
                    mx = float(np.max(patch_vars))
                    if med > 1.0 and (mx / med) > 40.0:
                        msg = "High sharpness variance ratio detected across image regions; may reflect uneven lighting or localized edits."
                        assessment.technical_integrity_indicators.append(msg)
                        assessment.findings.append(
                            VerificationFinding(
                                check_id="INTEGRITY-004",
                                check_type="integrity",
                                finding="Image-region sharpness variance indicator",
                                supporting_evidence=msg,
                                severity="info",
                                confidence=None,
                                recommended_action="Not proof of tampering; compare visually against printed original if uncertain.",
                            )
                        )

    return assessment
