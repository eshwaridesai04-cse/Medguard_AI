import json
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any, Optional

import numpy as np
import pandas as pd
from sqlalchemy.orm import Session

try:
    from sklearn.ensemble import IsolationForest
    _SKLEARN_AVAILABLE = True
except Exception:
    IsolationForest = None  # type: ignore[assignment]
    _SKLEARN_AVAILABLE = False

from app.models.report import MedicalReport, TrustedLabRecord
from app.models.user import User
from app.nlp.medical_parser import PARAM_BY_CODE, ParsedMedicalReport
from app.ocr.extractor import OCRExtractionResult


@dataclass
class VerificationCheckItem:
    check_name: str
    status: str  # passed | warning | info
    message: str


@dataclass
class VerificationOutcome:
    verification_status: str
    trust_score: float
    summary: str
    checks: list[VerificationCheckItem] = field(default_factory=list)
    ml_anomaly_note: str = ""
    trusted_match_record_code: Optional[str] = None

    def to_details_dict(self) -> dict[str, Any]:
        return {
            "checks": [c.__dict__ for c in self.checks],
            "ml_anomaly_note": self.ml_anomaly_note,
            "trusted_match_record_code": self.trusted_match_record_code,
            "responsible_ai_notice": (
                "Verification evaluates structural integrity, duplicate records, logical consistency, "
                "and trusted lab references. Abnormal medical values alone never classify a report as fake."
            ),
        }


def _fit_synthetic_plausibility_model():
    """
    Fit a lightweight IsolationForest on synthetic normalized parameter vectors
    (value relative to reference span) strictly to flag extreme/implausible OCR or unit errors,
    NOT clinical diagnoses. Explicitly documented as a synthetic statistical baseline.
    If Scikit-learn native extensions are blocked by OS policy, returns None and NumPy IQR is used.
    """
    if not _SKLEARN_AVAILABLE or IsolationForest is None:
        return None
    rng = np.random.default_rng(42)
    # Normalized position within or moderately near [0, 1] reference range
    normal_like = rng.normal(loc=0.5, scale=0.28, size=(400, 1))
    model = IsolationForest(contamination=0.03, random_state=42)
    model.fit(normal_like)
    return model


_SYNTHETIC_PLAUSIBILITY_MODEL = _fit_synthetic_plausibility_model()


def verify_medical_report(
    db: Session,
    *,
    patient: User,
    file_sha256: str,
    text_sha256: str,
    ocr_result: OCRExtractionResult,
    parsed: ParsedMedicalReport,
) -> VerificationOutcome:
    """
    Perform responsible multi-signal verification on an uploaded medical report.
    Statuses strictly follow responsible policy:
      - Verified Against Trusted Source
      - Duplicate Detected
      - Possible Inconsistency
      - Needs Manual Review
      - No Issue Detected in Available Checks
    """
    checks: list[VerificationCheckItem] = []
    score = 88.0

    # 1. Duplicate detection (exact file SHA-256 or identical normalized text hash for this patient)
    existing_exact = (
        db.query(MedicalReport)
        .filter(MedicalReport.patient_id == patient.id, MedicalReport.sha256_hash == file_sha256)
        .first()
    )
    existing_text = (
        db.query(MedicalReport)
        .filter(MedicalReport.patient_id == patient.id, MedicalReport.text_hash == text_sha256)
        .first()
    )
    is_duplicate = existing_exact is not None or existing_text is not None
    if existing_exact:
        checks.append(
            VerificationCheckItem(
                check_name="Duplicate Detection",
                status="warning",
                message=f"Exact file SHA-256 matches an existing uploaded report (Report #{existing_exact.id}).",
            )
        )
        score -= 25.0
    elif existing_text:
        checks.append(
            VerificationCheckItem(
                check_name="Duplicate Detection",
                status="warning",
                message=f"Extracted medical text closely matches an earlier report (Report #{existing_text.id}).",
            )
        )
        score -= 20.0
    else:
        checks.append(
            VerificationCheckItem(
                check_name="Duplicate Detection",
                status="passed",
                message="No duplicate file hash or duplicate text signature found in your records.",
            )
        )

    # 2. Missing information detection
    missing_fields: list[str] = []
    if not parsed.lab_name:
        missing_fields.append("Laboratory / Clinic header")
    if not parsed.report_date:
        missing_fields.append("Report date")
    if not parsed.patient_name:
        missing_fields.append("Patient name")
    if not parsed.parameters:
        missing_fields.append("Recognized lab parameters")

    if missing_fields:
        checks.append(
            VerificationCheckItem(
                check_name="Missing Information Check",
                status="warning",
                message=f"Missing or unreadable fields: {', '.join(missing_fields)}.",
            )
        )
        score -= min(25.0, 7.0 * len(missing_fields))
    else:
        checks.append(
            VerificationCheckItem(
                check_name="Missing Information Check",
                status="passed",
                message="Laboratory header, patient name, report date, and structured parameters were detected.",
            )
        )

    # 3. Logical & Data Consistency Checks (Pandas + NumPy)
    inconsistencies: list[str] = []
    if parsed.report_date:
        try:
            r_date = datetime.strptime(parsed.report_date, "%Y-%m-%d").date()
            if r_date > date.today():
                inconsistencies.append(f"Report date ({parsed.report_date}) is in the future.")
        except ValueError:
            inconsistencies.append("Report date format could not be validated.")

    if parsed.patient_name and patient.full_name:
        acct_tokens = set(patient.full_name.lower().split())
        rep_tokens = set(parsed.patient_name.lower().split())
        if acct_tokens and rep_tokens and acct_tokens.isdisjoint(rep_tokens):
            inconsistencies.append(
                f"Name on report ('{parsed.patient_name}') does not match account holder ('{patient.full_name}')."
            )

    if parsed.parameters:
        df = pd.DataFrame([p.__dict__ for p in parsed.parameters])
        for _, row in df.iterrows():
            code = row["code"]
            val = row["value_numeric"]
            pdef = PARAM_BY_CODE.get(code)
            if pdef and val is not None:
                if val < pdef.plausible_min or val > pdef.plausible_max:
                    inconsistencies.append(
                        f"{row['name']} value ({val} {row['unit']}) falls outside physiological/OCR plausibility bounds "
                        f"({pdef.plausible_min}–{pdef.plausible_max}); check for decimal or unit OCR error."
                    )
            printed_flag = row.get("printed_flag")
            computed_status = row.get("status")
            if printed_flag in {"high", "low", "normal"} and computed_status in {"high", "low", "normal"}:
                if printed_flag != computed_status:
                    inconsistencies.append(
                        f"{row['name']} printed flag ('{printed_flag}') differs from range check ('{computed_status}')."
                    )

        # Scikit-learn IsolationForest statistical outlier check on normalized span
        norm_positions = []
        for _, row in df.iterrows():
            if row["value_numeric"] is not None and row["ref_low"] is not None and row["ref_high"] is not None:
                span = max(float(row["ref_high"]) - float(row["ref_low"]), 1e-6)
                norm_positions.append([(float(row["value_numeric"]) - float(row["ref_low"])) / span])
        if norm_positions:
            arr = np.array(norm_positions, dtype=float)
            if _SYNTHETIC_PLAUSIBILITY_MODEL is not None:
                preds = _SYNTHETIC_PLAUSIBILITY_MODEL.predict(arr)
                extreme_count = int(np.sum(preds == -1))
                ml_note = (
                    f"Synthetic IsolationForest statistical baseline evaluated {len(norm_positions)} parameter(s); "
                    f"{extreme_count} statistical extreme(s) noted for human/OCR review (not a clinical or fraud verdict)."
                )
            else:
                extreme_count = int(np.sum((arr < -1.0) | (arr > 2.5)))
                ml_note = (
                    f"NumPy statistical plausibility baseline evaluated {len(norm_positions)} parameter(s); "
                    f"{extreme_count} extreme span outlier(s) noted for OCR review (not a clinical or fraud verdict)."
                )
        else:
            ml_note = "Insufficient numeric ranges for statistical plausibility scoring."
    else:
        ml_note = "No numeric lab parameters available for statistical plausibility scoring."

    if inconsistencies:
        checks.append(
            VerificationCheckItem(
                check_name="Inconsistency Detection",
                status="warning",
                message=" ".join(inconsistencies),
            )
        )
        score -= min(30.0, 12.0 * len(inconsistencies))
    else:
        checks.append(
            VerificationCheckItem(
                check_name="Inconsistency Detection",
                status="passed",
                message="Extracted values, units, flags, and dates are internally consistent.",
            )
        )

    # 4. Possible Modification & Image/OCR Integrity Indicators
    mod_indicators: list[str] = []
    suspicious_editors = ("photoshop", "gimp", "canva", "illustrator", "paint", "snapseed")
    meta_str = " ".join(ocr_result.pdf_metadata.values()).lower()
    for tool in suspicious_editors:
        if tool in meta_str:
            mod_indicators.append(f"PDF metadata references image/graphics editor ('{tool}').")

    if ocr_result.confidence < 55.0:
        mod_indicators.append(
            f"Low OCR recognition confidence ({ocr_result.confidence:.1f}%); image may be blurry, cropped, or altered."
        )
    for qm in ocr_result.quality_metrics:
        if qm.get("is_low_quality"):
            mod_indicators.append(
                f"Low image clarity detected (blur variance {qm.get('blur_score')}, contrast {qm.get('contrast_std')})."
            )
            break

    if mod_indicators:
        checks.append(
            VerificationCheckItem(
                check_name="Modification & Quality Indicators",
                status="warning",
                message=" ".join(mod_indicators),
            )
        )
        score -= 15.0
    else:
        checks.append(
            VerificationCheckItem(
                check_name="Modification & Quality Indicators",
                status="passed",
                message="No suspicious graphics-editor metadata or severe OCR quality anomalies detected.",
            )
        )

    # 5. Comparison with Trusted Original Record (if record_code exists)
    trusted_match_code: Optional[str] = None
    trusted_conflict = False
    if parsed.record_code:
        trusted = (
            db.query(TrustedLabRecord)
            .filter(TrustedLabRecord.record_code == parsed.record_code)
            .first()
        )
        if trusted:
            trusted_params = json.loads(trusted.parameters_json)
            mismatches: list[str] = []
            extracted_map = {p.code: p.value_numeric for p in parsed.parameters}
            for code, expected_val in trusted_params.items():
                if code in extracted_map and extracted_map[code] is not None:
                    if abs(float(extracted_map[code]) - float(expected_val)) > 0.05:
                        mismatches.append(f"{code}: report={extracted_map[code]} vs trusted={expected_val}")
            if mismatches:
                trusted_conflict = True
                checks.append(
                    VerificationCheckItem(
                        check_name="Trusted Source Comparison",
                        status="warning",
                        message=f"Record {trusted.record_code} found in trusted lab registry, but values differ: {'; '.join(mismatches)}.",
                    )
                )
                score -= 35.0
            else:
                trusted_match_code = trusted.record_code
                checks.append(
                    VerificationCheckItem(
                        check_name="Trusted Source Comparison",
                        status="passed",
                        message=f"Matched authoritative trusted lab record '{trusted.record_code}' from {trusted.lab_name}.",
                    )
                )
                score = min(99.0, score + 10.0)
        else:
            checks.append(
                VerificationCheckItem(
                    check_name="Trusted Source Comparison",
                    status="info",
                    message=f"Record ID '{parsed.record_code}' has no linked entry in the trusted lab registry.",
                )
            )
    else:
        checks.append(
            VerificationCheckItem(
                check_name="Trusted Source Comparison",
                status="info",
                message="No verifiable lab record code found on document; relying on structural and consistency checks.",
            )
        )

    score = round(max(10.0, min(99.0, score)), 1)

    # Responsible final status assignment
    if is_duplicate:
        final_status = "Duplicate Detected"
        summary = "This report matches a document or text already stored in your medical history."
    elif trusted_conflict or inconsistencies:
        final_status = "Possible Inconsistency"
        summary = (
            "One or more data or metadata inconsistencies were detected. "
            "Please compare against the printed original or consult your laboratory."
        )
    elif trusted_match_code and not mod_indicators and not missing_fields:
        final_status = "Verified Against Trusted Source"
        summary = (
            f"Report parameters and metadata match the authoritative record ({trusted_match_code}) "
            "with no structural anomalies detected."
        )
    elif missing_fields or mod_indicators or not parsed.parameters:
        final_status = "Needs Manual Review"
        summary = (
            "Some fields could not be read cleanly or image/metadata quality was reduced. "
            "Manual inspection against the printed report is recommended."
        )
    else:
        final_status = "No Issue Detected in Available Checks"
        summary = (
            "All automated structural, duplicate, and consistency checks passed. "
            "Note: Without a digital signature or trusted lab registry match, authenticity is not guaranteed."
        )

    return VerificationOutcome(
        verification_status=final_status,
        trust_score=score,
        summary=summary,
        checks=checks,
        ml_anomaly_note=ml_note,
        trusted_match_record_code=trusted_match_code,
    )
