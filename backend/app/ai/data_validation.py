import re
import uuid
from dataclasses import dataclass, field
from datetime import date, datetime, timezone
from typing import Optional

from app.core.config import get_settings

# Canonical parameter normalization map preserving original names
_PARAM_CANONICAL_MAP: dict[str, str] = {
    "hemoglobin": "Hemoglobin",
    "haemoglobin": "Hemoglobin",
    "hb": "Hemoglobin",
    "hgb": "Hemoglobin",
    "wbc": "WBC",
    "wbc count": "WBC",
    "white blood cell": "WBC",
    "white blood cell count": "WBC",
    "total leukocyte count": "WBC",
    "tlc": "WBC",
    "rbc": "RBC",
    "rbc count": "RBC",
    "red blood cell": "RBC",
    "red blood cell count": "RBC",
    "platelets": "Platelets",
    "platelet count": "Platelets",
    "platelet": "Platelets",
    "plt": "Platelets",
    "fasting blood glucose": "Fasting Blood Glucose",
    "fasting plasma glucose": "Fasting Blood Glucose",
    "fasting glucose": "Fasting Blood Glucose",
    "blood glucose": "Fasting Blood Glucose",
    "glucose": "Fasting Blood Glucose",
    "fbs": "Fasting Blood Glucose",
    "hba1c": "HbA1c",
    "glycated hemoglobin": "HbA1c",
    "a1c": "HbA1c",
    "serum creatinine": "Serum Creatinine",
    "creatinine": "Serum Creatinine",
    "total cholesterol": "Total Cholesterol",
    "cholesterol": "Total Cholesterol",
    "ldl cholesterol": "LDL Cholesterol",
    "ldl": "LDL Cholesterol",
    "hdl cholesterol": "HDL Cholesterol",
    "hdl": "HDL Cholesterol",
    "triglycerides": "Triglycerides",
    "tg": "Triglycerides",
    "vitamin d": "Vitamin D",
    "25-oh vitamin d": "Vitamin D",
    "tsh": "TSH",
    "thyroid stimulating hormone": "TSH",
    "t3": "T3",
    "total t3": "T3",
    "triiodothyronine": "T3",
    "total t4": "Total T4",
    "thyroxine": "Total T4",
    "free t4": "Free T4",
    "ft4": "Free T4",
    "alt (sgpt)": "ALT (SGPT)",
    "sgpt": "ALT (SGPT)",
    "alt": "ALT (SGPT)",
    "ast (sgot)": "AST (SGOT)",
    "sgot": "AST (SGOT)",
    "ast": "AST (SGOT)",
}

# Verified unit equivalence/conversion factors to canonical reporting unit
# Format: (canonical_param_or_*, raw_unit_lower) -> (canonical_unit, multiplier)
_UNIT_SYNONYMS: dict[str, str] = {
    "gm/dl": "g/dL",
    "g/dl": "g/dL",
    "g%": "g/dL",
    "g/l": "g/L",
    "mg/dl": "mg/dL",
    "mmol/l": "mmol/L",
    "umol/l": "umol/L",
    "nmol/l": "nmol/L",
    "miu/l": "mIU/L",
    "uiu/ml": "mIU/L",  # 1 uIU/mL == 1 mIU/L
    "ng/ml": "ng/mL",
    "ng/dl": "ng/dL",
    "ug/dl": "µg/dL",
    "µg/dl": "µg/dL",
    "pg/ml": "pg/mL",
    "u/l": "U/L",
    "iu/l": "U/L",
    "cells/ul": "cells/uL",
    "cells/cumm": "cells/uL",  # 1 cell/mm3 == 1 cell/uL
    "/cumm": "cells/uL",
    "x10^3/ul": "10^3/uL",
    "10^3/ul": "10^3/uL",
    "k/ul": "10^3/uL",
    "million/ul": "10^6/uL",
    "10^6/ul": "10^6/uL",
    "m/ul": "10^6/uL",
    "lakh/cumm": "lakh/cumm",
    "%": "%",
}

# Verified biochemical molar conversions (strictly factor-based, never guessed)
_UNIT_CONVERSIONS: dict[tuple[str, str], tuple[str, float]] = {
    ("Hemoglobin", "g/l"): ("g/dL", 0.1),
    ("Fasting Blood Glucose", "mmol/l"): ("mg/dL", 18.0182),
    ("Total Cholesterol", "mmol/l"): ("mg/dL", 38.67),
    ("LDL Cholesterol", "mmol/l"): ("mg/dL", 38.67),
    ("HDL Cholesterol", "mmol/l"): ("mg/dL", 38.67),
    ("Triglycerides", "mmol/l"): ("mg/dL", 88.57),
    ("Serum Creatinine", "umol/l"): ("mg/dL", 1.0 / 88.4),
    ("Vitamin D", "nmol/l"): ("ng/mL", 0.4006),
    ("Platelets", "lakh/cumm"): ("10^3/uL", 100.0),
    ("Platelets", "cells/ul"): ("10^3/uL", 0.001),
    ("WBC", "10^3/ul"): ("cells/uL", 1000.0),
}

_DATE_FORMATS = ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y", "%Y/%m/%d", "%d %b %Y", "%d %B %Y")


@dataclass(frozen=True)
class MedicalMeasurementInput:
    """Input payload for Part 1 medical data validation & normalization."""

    patient_id: uuid.UUID
    report_id: uuid.UUID
    laboratory_name: Optional[str]
    report_type: Optional[str]
    test_name: Optional[str]
    measured_value: Optional[str | float | int]
    unit: Optional[str]
    printed_reference_range: Optional[str]
    reference_min: Optional[float]
    reference_max: Optional[float]
    test_date: Optional[datetime | date | str]
    ocr_confidence: Optional[float]
    source_page: Optional[int]


@dataclass(frozen=True)
class NormalizedMeasurementResult:
    """Preserves original values alongside normalized values and validation flags."""

    patient_id: uuid.UUID
    report_id: uuid.UUID
    original_test_name: Optional[str]
    normalized_test_name: Optional[str]
    original_value_text: str
    normalized_value: Optional[float]
    original_unit: Optional[str]
    normalized_unit: Optional[str]
    printed_reference_range: Optional[str]
    reference_min: Optional[float]
    reference_max: Optional[float]
    normalized_ref_min: Optional[float]
    normalized_ref_max: Optional[float]
    test_date_iso: Optional[str]
    ocr_confidence: Optional[float]
    source_page: Optional[int]
    missing_fields: list[str] = field(default_factory=list)
    validation_issues: list[str] = field(default_factory=list)
    needs_manual_review: bool = False


@dataclass
class ReportValidationSummary:
    normalized_items: list[NormalizedMeasurementResult] = field(default_factory=list)
    duplicate_parameters_within_report: list[str] = field(default_factory=list)
    invalid_dates: list[str] = field(default_factory=list)
    low_ocr_confidence_items: list[str] = field(default_factory=list)
    missing_metadata_fields: list[str] = field(default_factory=list)


def normalize_parameter_name(raw_name: Optional[str]) -> Optional[str]:
    if not raw_name or not raw_name.strip():
        return None
    cleaned = " ".join(raw_name.strip().lower().split())
    return _PARAM_CANONICAL_MAP.get(cleaned, raw_name.strip())


def normalize_unit_and_value(
    canonical_param: Optional[str],
    raw_unit: Optional[str],
    numeric_val: Optional[float],
    ref_min: Optional[float],
    ref_max: Optional[float],
) -> tuple[Optional[str], Optional[float], Optional[float], Optional[float], bool]:
    """
    Normalize known laboratory units via verified conversion rules without guessing.
    Returns (norm_unit, norm_val, norm_ref_min, norm_ref_max, recognized_unit).
    """
    if not raw_unit or not raw_unit.strip():
        return None, numeric_val, ref_min, ref_max, False

    key = raw_unit.strip().lower().replace(" ", "")
    if canonical_param and (canonical_param, key) in _UNIT_CONVERSIONS:
        target_unit, factor = _UNIT_CONVERSIONS[(canonical_param, key)]
        n_val = round(numeric_val * factor, 4) if numeric_val is not None else None
        n_min = round(ref_min * factor, 4) if ref_min is not None else None
        n_max = round(ref_max * factor, 4) if ref_max is not None else None
        return target_unit, n_val, n_min, n_max, True

    if key in _UNIT_SYNONYMS:
        return _UNIT_SYNONYMS[key], numeric_val, ref_min, ref_max, True

    return raw_unit.strip(), numeric_val, ref_min, ref_max, False


def parse_and_validate_date(raw_date: Optional[datetime | date | str]) -> tuple[Optional[str], bool]:
    """Validate test date format and reject future dates. Returns (iso_date, is_valid)."""
    if raw_date is None:
        return None, True  # Missing handled separately by missing_fields

    parsed_d: Optional[date] = None
    if isinstance(raw_date, datetime):
        parsed_d = raw_date.date()
    elif isinstance(raw_date, date):
        parsed_d = raw_date
    elif isinstance(raw_date, str):
        s = raw_date.strip()
        if not s:
            return None, True
        try:
            parsed_d = datetime.fromisoformat(s.replace("Z", "+00:00")).date()
        except ValueError:
            for fmt in _DATE_FORMATS:
                try:
                    parsed_d = datetime.strptime(s, fmt).date()
                    break
                except ValueError:
                    continue
        if parsed_d is None:
            return None, False

    if parsed_d > datetime.now(timezone.utc).date():
        return parsed_d.isoformat(), False
    if parsed_d.year < 1900:
        return parsed_d.isoformat(), False
    return parsed_d.isoformat(), True


def validate_and_normalize_measurements(
    items: list[MedicalMeasurementInput],
    *,
    laboratory_name: Optional[str] = None,
) -> ReportValidationSummary:
    """
    Validate and normalize a report's extracted measurements (Part 1).
    Preserves original values, never fabricates missing fields, and flags uncertainty.
    """
    low_conf_threshold = get_settings().OCR_LOW_CONFIDENCE_THRESHOLD
    summary = ReportValidationSummary()
    if not laboratory_name or not laboratory_name.strip():
        summary.missing_metadata_fields.append("laboratory_name")

    seen_params: dict[str, int] = {}

    for item in items:
        missing: list[str] = []
        issues: list[str] = []

        norm_param = normalize_parameter_name(item.test_name)
        if norm_param is None:
            missing.append("test_name")
        else:
            seen_params[norm_param] = seen_params.get(norm_param, 0) + 1

        raw_val_str = "" if item.measured_value is None else str(item.measured_value).strip()
        num_val: Optional[float] = None
        if isinstance(item.measured_value, (int, float)):
            num_val = float(item.measured_value)
        elif raw_val_str:
            m_num = re.fullmatch(r"[+-]?\d+(?:\.\d+)?", raw_val_str)
            if m_num:
                num_val = float(raw_val_str)
            else:
                issues.append(f"Non-numeric measured value '{raw_val_str}'.")
        else:
            missing.append("measured_value")

        if not item.unit or not item.unit.strip():
            missing.append("unit")

        # Validate printed reference range without overwriting lab's printed values
        ref_min = item.reference_min
        ref_max = item.reference_max
        if (ref_min is None and ref_max is None) and not (item.printed_reference_range and item.printed_reference_range.strip()):
            missing.append("printed_reference_range")
        elif ref_min is not None and ref_max is not None and ref_min > ref_max:
            issues.append(f"Invalid printed reference range ({ref_min} > {ref_max}).")

        norm_unit, norm_val, norm_rmin, norm_rmax, unit_recognized = normalize_unit_and_value(
            norm_param, item.unit, num_val, ref_min, ref_max
        )
        if item.unit and item.unit.strip() and not unit_recognized:
            issues.append(f"Unrecognized unit '{item.unit.strip()}'; preserved original value.")

        iso_date, date_valid = parse_and_validate_date(item.test_date)
        if item.test_date is None:
            missing.append("test_date")
        elif not date_valid:
            msg = f"Invalid or future test date ({item.test_date})."
            issues.append(msg)
            if msg not in summary.invalid_dates:
                summary.invalid_dates.append(msg)

        if item.ocr_confidence is not None and item.ocr_confidence < low_conf_threshold:
            issues.append(f"Low OCR confidence ({item.ocr_confidence:.1f}%).")
            summary.low_ocr_confidence_items.append(norm_param or "unknown_parameter")

        needs_review = bool(missing or issues)
        summary.normalized_items.append(
            NormalizedMeasurementResult(
                patient_id=item.patient_id,
                report_id=item.report_id,
                original_test_name=item.test_name,
                normalized_test_name=norm_param,
                original_value_text=raw_val_str,
                normalized_value=norm_val,
                original_unit=item.unit,
                normalized_unit=norm_unit,
                printed_reference_range=item.printed_reference_range,
                reference_min=ref_min,
                reference_max=ref_max,
                normalized_ref_min=norm_rmin,
                normalized_ref_max=norm_rmax,
                test_date_iso=iso_date,
                ocr_confidence=item.ocr_confidence,
                source_page=item.source_page,
                missing_fields=missing,
                validation_issues=issues,
                needs_manual_review=needs_review,
            )
        )

    summary.duplicate_parameters_within_report = [
        name for name, count in seen_params.items() if count > 1
    ]
    return summary
