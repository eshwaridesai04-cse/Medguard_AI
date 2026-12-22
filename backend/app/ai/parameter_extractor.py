import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Optional

import numpy as np
import pandas as pd

from app.ai.ocr_engine import OCRPageResult
from app.core.config import get_settings


@dataclass(frozen=True)
class ParameterSpec:
    canonical_name: str
    aliases: tuple[str, ...]
    plausible_min: float
    plausible_max: float


PARAMETER_SPECS: tuple[ParameterSpec, ...] = (
    ParameterSpec(
        canonical_name="Hemoglobin",
        aliases=("hemoglobin", "haemoglobin", "hb", "hgb"),
        plausible_min=2.0,
        plausible_max=25.0,
    ),
    ParameterSpec(
        canonical_name="WBC",
        aliases=(
            "white blood cell count",
            "white blood cell",
            "wbc count",
            "total leukocyte count",
            "leukocyte count",
            "wbc",
            "tlc",
        ),
        plausible_min=100.0,
        plausible_max=200000.0,
    ),
    ParameterSpec(
        canonical_name="RBC",
        aliases=(
            "red blood cell count",
            "red blood cell",
            "rbc count",
            "erythrocyte count",
            "rbc",
        ),
        plausible_min=0.5,
        plausible_max=12.0,
    ),
    ParameterSpec(
        canonical_name="Platelets",
        aliases=("platelet count", "platelets", "plt"),
        plausible_min=5.0,
        plausible_max=2000.0,
    ),
    ParameterSpec(
        canonical_name="Fasting Blood Glucose",
        aliases=(
            "fasting blood glucose",
            "fasting plasma glucose",
            "fasting glucose",
            "blood glucose fasting",
            "blood sugar fasting",
            "glucose fasting",
            "glucose",
            "fbs",
        ),
        plausible_min=15.0,
        plausible_max=900.0,
    ),
    ParameterSpec(
        canonical_name="HbA1c",
        aliases=("glycated hemoglobin", "glycosylated hemoglobin", "hba1c", "a1c"),
        plausible_min=2.0,
        plausible_max=22.0,
    ),
    ParameterSpec(
        canonical_name="Serum Creatinine",
        aliases=("serum creatinine", "creatinine"),
        plausible_min=0.05,
        plausible_max=25.0,
    ),
    ParameterSpec(
        canonical_name="Total Cholesterol",
        aliases=("total cholesterol", "cholesterol total", "serum cholesterol", "cholesterol"),
        plausible_min=30.0,
        plausible_max=900.0,
    ),
    ParameterSpec(
        canonical_name="LDL Cholesterol",
        aliases=("ldl cholesterol", "ldl-c", "ldl"),
        plausible_min=5.0,
        plausible_max=600.0,
    ),
    ParameterSpec(
        canonical_name="HDL Cholesterol",
        aliases=("hdl cholesterol", "hdl-c", "hdl"),
        plausible_min=5.0,
        plausible_max=200.0,
    ),
    ParameterSpec(
        canonical_name="Triglycerides",
        aliases=("triglycerides", "triglyceride", "tg"),
        plausible_min=10.0,
        plausible_max=3000.0,
    ),
    ParameterSpec(
        canonical_name="Vitamin D",
        aliases=("25-oh vitamin d", "25 hydroxy vitamin d", "vitamin d3", "vitamin d"),
        plausible_min=1.0,
        plausible_max=300.0,
    ),
    ParameterSpec(
        canonical_name="TSH",
        aliases=("thyroid stimulating hormone", "tsh"),
        plausible_min=0.001,
        plausible_max=200.0,
    ),
    ParameterSpec(
        canonical_name="T3",
        aliases=("total t3", "triiodothyronine", "t3"),
        plausible_min=1.0,
        plausible_max=1000.0,
    ),
    ParameterSpec(
        canonical_name="Total T4",
        aliases=("total t4", "thyroxine"),
        plausible_min=0.1,
        plausible_max=50.0,
    ),
    ParameterSpec(
        canonical_name="Free T4",
        aliases=("free t4", "ft4"),
        plausible_min=0.01,
        plausible_max=20.0,
    ),
    ParameterSpec(
        canonical_name="ALT (SGPT)",
        aliases=("alanine aminotransferase", "alt (sgpt)", "sgpt (alt)", "sgpt", "alt"),
        plausible_min=1.0,
        plausible_max=5000.0,
    ),
    ParameterSpec(
        canonical_name="AST (SGOT)",
        aliases=("aspartate aminotransferase", "ast (sgot)", "sgot (ast)", "sgot", "ast"),
        plausible_min=1.0,
        plausible_max=5000.0,
    ),
)

_UNIT_CHOICES = (
    r"(g/dl|gm/dl|g%|mg/dl|ug/dl|µg/dl|ng/dl|mmol/l|umol/l|miu/l|uiu/ml|ng/ml|pg/ml|u/l|iu/l|"
    r"cells/ul|cells/cumm|/cumm|10\^3/ul|x10\^3/ul|10\^6/ul|million/ul|k/ul|m/ul|lakh/cumm|%)"
)
_UNIT_PATTERN = re.compile(
    rf"^{_UNIT_CHOICES}(?:\b|(?=\s|$))",
    re.IGNORECASE,
)
_UNIT_SEARCH_PATTERN = re.compile(
    rf"(?<![A-Za-z0-9µ]){_UNIT_CHOICES}(?:\b|(?=\s|$))",
    re.IGNORECASE,
)


def _standalone_unit(text: str) -> Optional[str]:
    cleaned = text.strip()
    match = _UNIT_PATTERN.match(cleaned)
    if match and not cleaned[match.end():].strip():
        return match.group(1)
    return None


_RANGE_PATTERN = re.compile(
    r"(\d+(?:\.\d+)?)\s*(?:-|to|–|—)\s*(\d+(?:\.\d+)?)"
)

_UPPER_OR_LOWER_BOUND_PATTERN = re.compile(
    r"([<>]=?)\s*(\d+(?:\.\d+)?)"
)

_DATE_FORMATS = (
    "%Y-%m-%d",
    "%d-%m-%Y",
    "%d/%m/%Y",
    "%Y/%m/%d",
    "%d %b %Y",
    "%d %B %Y",
    "%d %b, %Y",
    "%d %B, %Y",
    "%d-%b-%Y",
    "%d-%B-%Y",
)


@dataclass
class ExtractedParameterRecord:
    test_name: str
    numerical_value: Optional[float]
    original_value_text: str
    unit: Optional[str]
    reference_min: Optional[float]
    reference_max: Optional[float]
    reference_range_text: Optional[str]
    measured_at: Optional[datetime]
    page_number: int
    extraction_confidence: float
    needs_manual_confirmation: bool
    original_extracted_text: str


@dataclass
class ParsedReportMeasurements:
    measured_at: Optional[datetime]
    parameters: list[ExtractedParameterRecord] = field(default_factory=list)


def _parse_date_string(raw: str) -> Optional[datetime]:
    cleaned = re.sub(r"(\d{1,2})(?:st|nd|rd|th)\b", r"\1", raw.strip(), flags=re.IGNORECASE)
    cleaned = cleaned.replace(",", "")
    for fmt in _DATE_FORMATS:
        try:
            dt = datetime.strptime(cleaned, fmt)
            return dt.replace(tzinfo=timezone.utc)
        except ValueError:
            continue
    return None


def _extract_report_date(pages: list[OCRPageResult]) -> Optional[datetime]:
    """Search header lines across pages for a printed report/examination/collection date (same-line or two-line)."""
    label_re = re.compile(
        r"^(?:date\s+of\s+examination|examination\s+date|exam\s+date|study\s+date|"
        r"report\s*date|sample\s*date|collection\s*date|specimen\s*date|test\s*date|"
        r"date\s*collected|collected\s*on|date\s*of\s*test|date)\s*[:\-]?$",
        re.IGNORECASE,
    )
    same_line_re = re.compile(
        r"(?:date\s+of\s+examination|examination\s+date|exam\s+date|study\s+date|"
        r"report\s*date|sample\s*date|collection\s*date|specimen\s*date|test\s*date|"
        r"date\s*collected|collected\s*on|date\s*of\s*test|date)\s*[:\-]?\s*"
        r"(\d{4}[-/]\d{1,2}[-/]\d{1,2}|\d{1,2}[-/]\d{1,2}[-/]\d{4}|"
        r"\d{1,2}(?:st|nd|rd|th)?\s+[A-Za-z]{3,9},?\s+\d{4}|"
        r"\d{1,2}-[A-Za-z]{3,9}-\d{4})",
        re.IGNORECASE,
    )
    for page in pages:
        lines = [ln.strip() for ln in page.text.splitlines()[:35] if ln.strip()]
        for i, line in enumerate(lines):
            m_labeled = same_line_re.search(line)
            if m_labeled:
                dt = _parse_date_string(m_labeled.group(1))
                if dt is not None:
                    return dt
            if label_re.match(line) and i + 1 < len(lines):
                dt = _parse_date_string(lines[i + 1])
                if dt is not None:
                    return dt
    return None


def extract_medical_parameters(pages: list[OCRPageResult]) -> ParsedReportMeasurements:
    """
    Extract structured clinical parameters from OCR page results without inventing
    missing units, values, or reference ranges.
    Marks uncertain or low-confidence measurements with `needs_manual_confirmation=True`.
    """
    low_conf_threshold = get_settings().OCR_LOW_CONFIDENCE_THRESHOLD
    report_date = _extract_report_date(pages)
    extracted: list[ExtractedParameterRecord] = []
    seen_canonical: dict[str, int] = {}

    for page in pages:
        page_conf = float(page.confidence) if page.confidence is not None else 50.0
        raw_lines = [ln.strip() for ln in page.text.splitlines() if ln.strip()]
        idx_line = 0
        while idx_line < len(raw_lines):
            line = " ".join(raw_lines[idx_line].split()).strip()
            idx_line += 1
            if not line:
                continue

            # Skip long prose/narrative sentences so words like "elevated TSH with reduced Free T4 is..."
            # are never mistaken for laboratory measurement rows.
            if len(line.split()) > 12:
                continue

            line_lower = line.lower()
            matched_spec: Optional[ParameterSpec] = None
            matched_alias: Optional[str] = None

            for spec in PARAMETER_SPECS:
                for alias in spec.aliases:
                    if re.search(rf"(?<![a-z0-9]){re.escape(alias)}(?![a-z0-9])", line_lower):
                        matched_spec = spec
                        matched_alias = alias
                        break
                if matched_spec is not None:
                    break

            if matched_spec is None or matched_alias is None:
                continue

            # Strip matched alias so numbers inside names (e.g., HbA1c, 25-OH) are skipped
            remainder = re.sub(
                rf"^.*?{re.escape(matched_alias)}(?![a-z0-9])",
                "",
                line,
                count=1,
                flags=re.IGNORECASE,
            ).strip(" :-\t")

            # Support multi-line digital PDF table cells:
            #   TSH
            #   12.5 mIU/L
            #   0.4–4.0 mIU/L
            joined_from_next = False
            joined_unit: Optional[str] = None
            source_lines = [line]
            if idx_line < len(raw_lines):
                next_ln = " ".join(raw_lines[idx_line].split()).strip()
                remainder_unit = _UNIT_SEARCH_PATTERN.search(remainder)
                remainder_without_unit = (
                    _UNIT_SEARCH_PATTERN.sub("", remainder).strip(" \t:()[]")
                    if remainder_unit
                    else remainder
                )
                can_join_next = not remainder or (
                    remainder_unit is not None and not remainder_without_unit
                )
                numeric_line = re.compile(
                    r"^[+-]?\d+(?:\.\d+)?(?:\s+[a-zA-Zµ%/\^0-9]+)?$"
                )

                if can_join_next and numeric_line.match(next_ln):
                    if remainder_unit:
                        joined_unit = remainder_unit.group(1)
                    remainder = next_ln
                    joined_from_next = True
                    source_lines.append(next_ln)
                    idx_line += 1
                elif can_join_next and next_ln.upper() == "UNREADABLE":
                    remainder = next_ln
                    joined_from_next = True
                    source_lines.append(next_ln)
                    idx_line += 1
                elif can_join_next and not remainder:
                    unit_on_line = _standalone_unit(next_ln.strip("()[] "))
                    if (
                        unit_on_line
                        and idx_line + 1 < len(raw_lines)
                        and numeric_line.match(" ".join(raw_lines[idx_line + 1].split()).strip())
                    ):
                        joined_unit = unit_on_line
                        value_line = " ".join(raw_lines[idx_line + 1].split()).strip()
                        remainder = value_line
                        joined_from_next = True
                        source_lines.extend((next_ln, value_line))
                        idx_line += 2

            searchable_remainder = _UNIT_SEARCH_PATTERN.sub(
                lambda match: " " * len(match.group()),
                remainder,
            )
            if re.search(r"[+-]?\d+(?:\.\d+)?", searchable_remainder):
                number_match = re.search(r"[+-]?\d+(?:\.\d+)?", searchable_remainder)
                if number_match:
                    after_value = remainder[number_match.end():].strip()
                    has_unit = bool(_UNIT_SEARCH_PATTERN.search(remainder))
                    has_range = bool(
                        _RANGE_PATTERN.search(after_value)
                        or _UPPER_OR_LOWER_BOUND_PATTERN.search(after_value)
                    )
                    for _ in range(2):
                        if idx_line >= len(raw_lines):
                            break
                        continuation = " ".join(raw_lines[idx_line].split()).strip()
                        range_match = (
                            _RANGE_PATTERN.search(continuation)
                            or _UPPER_OR_LOWER_BOUND_PATTERN.search(continuation)
                        )
                        unit_match = _standalone_unit(continuation)
                        if range_match and not has_range:
                            remainder = f"{remainder} {continuation}"
                            has_range = True
                            has_unit = bool(_UNIT_SEARCH_PATTERN.search(remainder))
                            source_lines.append(continuation)
                        elif unit_match and not has_unit:
                            remainder = f"{remainder} {continuation}"
                            joined_unit = unit_match
                            has_unit = True
                            source_lines.append(continuation)
                        else:
                            break
                        idx_line += 1
                        searchable_remainder = _UNIT_SEARCH_PATTERN.sub(
                            lambda match: " " * len(match.group()),
                            remainder,
                        )

            m_num = re.search(r"([+-]?\d+(?:\.\d+)?)", searchable_remainder)
            if m_num:
                val_text = m_num.group(1)
                try:
                    num_val: Optional[float] = float(val_text)
                except ValueError:
                    num_val = None
                after_val = remainder[m_num.end():].strip()
            else:
                # Skip bare heading/prose mentions that have no numeric value at all
                if not joined_from_next and not re.search(r"[:=]", line):
                    continue
                val_text = remainder[:60] if remainder else "UNREADABLE"
                num_val = None
                after_val = ""

            # Extract printed unit only if actually present (never fabricate a default unit)
            unit: Optional[str] = None
            m_unit = _UNIT_SEARCH_PATTERN.search(remainder)
            if m_unit:
                unit = m_unit.group(1)
            elif after_val:
                m_loose = re.match(
                    r"^([a-zA-Zµ%]+(?:\s*/\s*[a-zA-Z0-9^]+)?)",
                    after_val,
                )
                stop_words = {"normal", "high", "low", "ref", "range", "to", "is", "are", "was", "with", "and", "or", "in", "of", "the", "a", "an", "for", "consistent"}
                if m_loose and m_loose.group(1).lower() not in stop_words:
                    candidate = m_loose.group(1).replace(" ", "")
                    if len(candidate) <= 16:
                        unit = candidate
            if joined_unit:
                unit = joined_unit

            # Extract printed reference range only (never assume universal range)
            ref_min: Optional[float] = None
            ref_max: Optional[float] = None
            ref_text: Optional[str] = None
            search_range_in = after_val
            m_range = _RANGE_PATTERN.search(search_range_in)
            if m_range:
                r1 = float(m_range.group(1))
                r2 = float(m_range.group(2))
                ref_min = min(r1, r2)
                ref_max = max(r1, r2)
                ref_text = f"{m_range.group(1)} - {m_range.group(2)}"
            else:
                m_bound = _UPPER_OR_LOWER_BOUND_PATTERN.search(search_range_in)
                if m_bound:
                    op_sym, bound_val = m_bound.group(1), float(m_bound.group(2))
                    ref_text = f"{op_sym} {m_bound.group(2)}"
                    if op_sym.startswith("<"):
                        ref_max = bound_val
                    else:
                        ref_min = bound_val

            # Compute extraction confidence and manual-confirmation flag
            conf_score = page_conf
            uncertain = False
            if num_val is None:
                uncertain = True
                conf_score = min(conf_score, 40.0)
            else:
                plausibility_value = num_val
                if matched_spec.canonical_name == "WBC" and unit and re.search(
                    r"(?:10|x10)\^3|(?:^|/)k(?:/|$)",
                    unit,
                    re.IGNORECASE,
                ):
                    plausibility_value *= 1000
                if (
                    plausibility_value < matched_spec.plausible_min
                    or plausibility_value > matched_spec.plausible_max
                ):
                    uncertain = True
                    conf_score = min(conf_score, 55.0)
            if unit is None:
                uncertain = True
                conf_score = min(conf_score, 68.0)
            if page_conf < low_conf_threshold or page.low_quality_image:
                uncertain = True

            record = ExtractedParameterRecord(
                test_name=matched_spec.canonical_name,
                numerical_value=num_val,
                original_value_text=val_text,
                unit=unit,
                reference_min=ref_min,
                reference_max=ref_max,
                reference_range_text=ref_text,
                measured_at=report_date,
                page_number=page.page_number,
                extraction_confidence=round(float(np.clip(conf_score, 0.0, 100.0)), 2),
                needs_manual_confirmation=uncertain,
                original_extracted_text="\n".join(source_lines),
            )
            existing_idx = seen_canonical.get(matched_spec.canonical_name)
            if existing_idx is None:
                seen_canonical[matched_spec.canonical_name] = len(extracted)
                extracted.append(record)
            elif extracted[existing_idx].numerical_value is None and num_val is not None:
                extracted[existing_idx] = record

    # Normalize ordering stably with Pandas when parameters exist
    if extracted:
        df = pd.DataFrame(
            [
                {
                    "idx": i,
                    "page_number": rec.page_number,
                    "test_name": rec.test_name,
                }
                for i, rec in enumerate(extracted)
            ]
        ).sort_values(["page_number", "idx"], kind="stable")
        extracted = [extracted[int(i)] for i in df["idx"].tolist()]

    return ParsedReportMeasurements(measured_at=report_date, parameters=extracted)
