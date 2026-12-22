import re
from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional


@dataclass(frozen=True)
class ParameterDefinition:
    code: str
    canonical_name: str
    aliases: tuple[str, ...]
    default_unit: str
    default_ref_low: float
    default_ref_high: float
    plausible_min: float
    plausible_max: float
    category: str


# Canonical medical parameter catalog used by NLP regex/synonym matcher
PARAMETER_CATALOG: tuple[ParameterDefinition, ...] = (
    ParameterDefinition(
        code="HEMOGLOBIN",
        canonical_name="Hemoglobin",
        aliases=("hemoglobin", "haemoglobin", "hb", "hgb"),
        default_unit="g/dL",
        default_ref_low=12.0,
        default_ref_high=16.5,
        plausible_min=3.0,
        plausible_max=25.0,
        category="Complete Blood Count",
    ),
    ParameterDefinition(
        code="WBC",
        canonical_name="White Blood Cell Count (WBC)",
        aliases=("white blood cell", "wbc count", "wbc", "total leukocyte count", "tlc", "leukocytes"),
        default_unit="cells/uL",
        default_ref_low=4000.0,
        default_ref_high=11000.0,
        plausible_min=500.0,
        plausible_max=100000.0,
        category="Complete Blood Count",
    ),
    ParameterDefinition(
        code="RBC",
        canonical_name="Red Blood Cell Count (RBC)",
        aliases=("red blood cell", "rbc count", "rbc", "erythrocytes"),
        default_unit="million/uL",
        default_ref_low=4.2,
        default_ref_high=5.9,
        plausible_min=1.0,
        plausible_max=10.0,
        category="Complete Blood Count",
    ),
    ParameterDefinition(
        code="PLATELETS",
        canonical_name="Platelet Count",
        aliases=("platelet count", "platelets", "plt"),
        default_unit="x10^3/uL",
        default_ref_low=150.0,
        default_ref_high=450.0,
        plausible_min=10.0,
        plausible_max=1500.0,
        category="Complete Blood Count",
    ),
    ParameterDefinition(
        code="GLUCOSE_FASTING",
        canonical_name="Fasting Blood Glucose",
        aliases=("fasting blood glucose", "fasting glucose", "fbs", "blood sugar fasting", "glucose fasting"),
        default_unit="mg/dL",
        default_ref_low=70.0,
        default_ref_high=99.0,
        plausible_min=20.0,
        plausible_max=700.0,
        category="Diabetes & Metabolic",
    ),
    ParameterDefinition(
        code="HBA1C",
        canonical_name="HbA1c (Glycated Hemoglobin)",
        aliases=("hba1c", "glycated hemoglobin", "a1c"),
        default_unit="%",
        default_ref_low=4.0,
        default_ref_high=5.6,
        plausible_min=2.5,
        plausible_max=20.0,
        category="Diabetes & Metabolic",
    ),
    ParameterDefinition(
        code="TOTAL_CHOLESTEROL",
        canonical_name="Total Cholesterol",
        aliases=("total cholesterol", "cholesterol total", "serum cholesterol"),
        default_unit="mg/dL",
        default_ref_low=125.0,
        default_ref_high=200.0,
        plausible_min=40.0,
        plausible_max=600.0,
        category="Lipid Profile",
    ),
    ParameterDefinition(
        code="LDL",
        canonical_name="LDL Cholesterol",
        aliases=("ldl cholesterol", "ldl-c", "ldl"),
        default_unit="mg/dL",
        default_ref_low=0.0,
        default_ref_high=100.0,
        plausible_min=5.0,
        plausible_max=400.0,
        category="Lipid Profile",
    ),
    ParameterDefinition(
        code="HDL",
        canonical_name="HDL Cholesterol",
        aliases=("hdl cholesterol", "hdl-c", "hdl"),
        default_unit="mg/dL",
        default_ref_low=40.0,
        default_ref_high=80.0,
        plausible_min=10.0,
        plausible_max=150.0,
        category="Lipid Profile",
    ),
    ParameterDefinition(
        code="TRIGLYCERIDES",
        canonical_name="Triglycerides",
        aliases=("triglycerides", "triglyceride", "tg"),
        default_unit="mg/dL",
        default_ref_low=30.0,
        default_ref_high=150.0,
        plausible_min=15.0,
        plausible_max=1500.0,
        category="Lipid Profile",
    ),
    ParameterDefinition(
        code="CREATININE",
        canonical_name="Serum Creatinine",
        aliases=("serum creatinine", "creatinine"),
        default_unit="mg/dL",
        default_ref_low=0.6,
        default_ref_high=1.3,
        plausible_min=0.1,
        plausible_max=18.0,
        category="Kidney Function",
    ),
    ParameterDefinition(
        code="ALT",
        canonical_name="ALT (SGPT)",
        aliases=("alt (sgpt)", "sgpt (alt)", "alanine aminotransferase", "sgpt", "alt"),
        default_unit="U/L",
        default_ref_low=7.0,
        default_ref_high=56.0,
        plausible_min=1.0,
        plausible_max=2000.0,
        category="Liver Function",
    ),
    ParameterDefinition(
        code="AST",
        canonical_name="AST (SGOT)",
        aliases=("ast (sgot)", "sgot (ast)", "aspartate aminotransferase", "sgot", "ast"),
        default_unit="U/L",
        default_ref_low=10.0,
        default_ref_high=40.0,
        plausible_min=1.0,
        plausible_max=2000.0,
        category="Liver Function",
    ),
    ParameterDefinition(
        code="TSH",
        canonical_name="Thyroid Stimulating Hormone (TSH)",
        aliases=("thyroid stimulating hormone", "tsh"),
        default_unit="mIU/L",
        default_ref_low=0.4,
        default_ref_high=4.5,
        plausible_min=0.01,
        plausible_max=150.0,
        category="Thyroid Profile",
    ),
    ParameterDefinition(
        code="VITAMIN_D",
        canonical_name="Vitamin D (25-OH)",
        aliases=("vitamin d", "25-oh vitamin d", "25 hydroxy vitamin d"),
        default_unit="ng/mL",
        default_ref_low=30.0,
        default_ref_high=100.0,
        plausible_min=2.0,
        plausible_max=250.0,
        category="Vitamins",
    ),
)

PARAM_BY_CODE = {p.code: p for p in PARAMETER_CATALOG}


@dataclass
class ParsedParameter:
    code: str
    name: str
    value_numeric: Optional[float]
    value_text: str
    unit: str
    ref_low: Optional[float]
    ref_high: Optional[float]
    status: str  # normal | low | high | unknown
    printed_flag: Optional[str] = None
    confidence: float = 0.9


@dataclass
class ParsedMedicalReport:
    lab_name: Optional[str] = None
    patient_name: Optional[str] = None
    report_date: Optional[str] = None  # ISO YYYY-MM-DD
    record_code: Optional[str] = None
    report_category: str = "General Lab"
    is_synthetic_marker: bool = False
    parameters: list[ParsedParameter] = field(default_factory=list)
    unmatched_lines: list[str] = field(default_factory=list)


def _normalize_date(raw_date: str) -> Optional[str]:
    raw_date = raw_date.strip()
    for fmt in ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y", "%m/%d/%Y", "%d %b %Y", "%d %B %Y"):
        try:
            return datetime.strptime(raw_date, fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue
    return None


def _compute_status(val: Optional[float], low: Optional[float], high: Optional[float]) -> str:
    if val is None or low is None or high is None:
        return "unknown"
    if val < low:
        return "low"
    if val > high:
        return "high"
    return "normal"


def parse_medical_report_text(text: str) -> ParsedMedicalReport:
    """Extract structured metadata and medical test parameters from OCR text."""
    result = ParsedMedicalReport()
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    joined_lower = text.lower()
    result.is_synthetic_marker = "synthetic" in joined_lower or "sample demo" in joined_lower

    # Header extraction
    for line in lines[:12]:
        low = line.lower()
        if not result.lab_name and any(k in low for k in ("diagnostic", "laboratory", "labs", "medical center", "hospital", "clinic")):
            result.lab_name = line[:120]
        if not result.patient_name:
            m_pat = re.search(r"(?:patient\s*name|name)\s*[:\-]\s*([A-Za-z .']{2,60})", line, re.IGNORECASE)
            if m_pat:
                result.patient_name = m_pat.group(1).strip()
        if not result.record_code:
            m_rec = re.search(r"(?:report\s*id|record\s*code|ref\s*no)\s*[:\-#]*\s*([A-Z0-9\-]{5,40})", line, re.IGNORECASE)
            if m_rec:
                result.record_code = m_rec.group(1).strip().upper()
        if not result.report_date:
            m_date = re.search(
                r"(?:report\s*date|date|collected\s*on)\s*[:\-]?\s*(\d{4}-\d{2}-\d{2}|\d{2}[/-]\d{2}[/-]\d{4}|\d{1,2}\s+[A-Za-z]{3,9}\s+\d{4})",
                line,
                re.IGNORECASE,
            )
            if m_date:
                parsed = _normalize_date(m_date.group(1))
                if parsed:
                    result.report_date = parsed

    # Fallback date scan anywhere in first 25 lines
    if not result.report_date:
        for line in lines[:25]:
            m_any = re.search(r"\b(\d{4}-\d{2}-\d{2}|\d{2}[/-]\d{2}[/-]\d{4})\b", line)
            if m_any:
                parsed = _normalize_date(m_any.group(1))
                if parsed:
                    result.report_date = parsed
                    break

    seen_codes: set[str] = set()
    category_counts: dict[str, int] = {}

    # Parameter extraction line by line
    for line in lines:
        line_low = line.lower()
        matched_def: Optional[ParameterDefinition] = None
        for pdef in PARAMETER_CATALOG:
            for alias in pdef.aliases:
                if re.search(rf"(?<![a-z0-9]){re.escape(alias)}(?![a-z0-9])", line_low):
                    matched_def = pdef
                    break
            if matched_def:
                break

        if not matched_def or matched_def.code in seen_codes:
            continue

        # Remove alias prefix so numbers inside parameter names (e.g. HbA1c, 25-OH) don't confuse value capture
        cleaned = line_low
        for alias in matched_def.aliases:
            cleaned = re.sub(rf"(?<![a-z0-9]){re.escape(alias)}(?![a-z0-9])", " ", cleaned)

        # Look for value, optional unit, optional ref range, optional printed flag
        m_val = re.search(r"(\d+(?:\.\d+)?)", cleaned)
        if not m_val:
            continue
        val_num = float(m_val.group(1))
        val_text = m_val.group(1)

        # Extract unit right after value if present
        after_val = cleaned[m_val.end():].strip()
        m_unit = re.match(r"^([a-zA-Z%/\^0-9]+(?:/[a-zA-Z0-9]+)?)", after_val)
        unit = matched_def.default_unit
        if m_unit and not re.match(r"^\d+(\.\d+)?$", m_unit.group(1)):
            candidate_unit = m_unit.group(1)
            if candidate_unit not in {"low", "high", "normal", "ref", "range"}:
                # Preserve original casing from source line where possible
                unit = candidate_unit

        # Extract reference range e.g. 12.0 - 16.5 or 70-99
        m_range = re.search(r"(\d+(?:\.\d+)?)\s*(?:-|to|–)\s*(\d+(?:\.\d+)?)", after_val)
        if m_range:
            ref_low = float(m_range.group(1))
            ref_high = float(m_range.group(2))
        else:
            ref_low = matched_def.default_ref_low
            ref_high = matched_def.default_ref_high

        printed_flag = None
        m_flag = re.search(r"\b(high|low|normal|abnormal|critical)\b", after_val, re.IGNORECASE)
        if m_flag:
            printed_flag = m_flag.group(1).lower()

        status = _compute_status(val_num, ref_low, ref_high)
        seen_codes.add(matched_def.code)
        category_counts[matched_def.category] = category_counts.get(matched_def.category, 0) + 1

        result.parameters.append(
            ParsedParameter(
                code=matched_def.code,
                name=matched_def.canonical_name,
                value_numeric=val_num,
                value_text=val_text,
                unit=unit,
                ref_low=ref_low,
                ref_high=ref_high,
                status=status,
                printed_flag=printed_flag,
                confidence=0.92 if m_range else 0.85,
            )
        )

    if category_counts:
        result.report_category = max(category_counts, key=category_counts.get)

    return result
