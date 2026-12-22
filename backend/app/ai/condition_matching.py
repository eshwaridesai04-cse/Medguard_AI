import re
import unicodedata
from typing import Any, Optional


_CONDITION_ALIASES = {
    "type_1_diabetes": {
        "type 1 diabetes",
        "type 1 diabetes mellitus",
        "type i diabetes mellitus",
        "type i diabetes",
        "type 1 dm",
        "t1dm",
        "dm1",
    },
    "type_2_diabetes": {
        "type 2 diabetes",
        "type 2 diabetes mellitus",
        "type ii diabetes mellitus",
        "type ii diabetes",
        "type ii dm",
        "type 2 dm",
        "t2dm",
        "dm2",
    },
    "diabetes": {"diabetes", "diabetes mellitus", "dm"},
    "prediabetes": {"prediabetes", "pre diabetes"},
    "hypothyroidism": {"hypothyroidism", "primary hypothyroidism", "hypothyroid", "underactive thyroid"},
    "hyperthyroidism": {"hyperthyroidism", "primary hyperthyroidism", "hyperthyroid", "overactive thyroid"},
    "anaemia": {"anaemia", "anemia"},
    "iron_deficiency_anaemia": {
        "iron deficiency anaemia",
        "iron deficiency anemia",
    },
    "high_cholesterol": {
        "high cholesterol",
        "hypercholesterolemia",
        "hypercholesterolaemia",
        "hyperlipidemia",
        "hyperlipidaemia",
        "dyslipidemia",
        "dyslipidaemia",
    },
    "hypertension": {
        "hypertension",
        "essential hypertension",
        "high blood pressure",
    },
    "chronic_kidney_disease": {
        "chronic kidney disease",
        "chronic renal disease",
        "ckd",
    },
}

_ALIAS_TO_KEY = {
    alias: key for key, aliases in _CONDITION_ALIASES.items() for alias in aliases
}
_FIELD_NAMES = (
    "diagnosis_as_documented",
    "diagnosis_impression",
    "documented_diagnosis",
    "clinical_diagnosis",
    "assessment",
    "diagnosis",
    "final_diagnosis",
    "impression",
    "clinical_indication",
    "indication",
)
_LAB_LABELS = (
    "final diagnosis",
    "primary diagnosis",
    "clinical diagnosis",
    "diagnosis",
    "clinical context",
    "impression",
    "assessment",
    "clinical indication",
    "indication",
)
_SAMPLE_REPORT_MARKER = re.compile(
    r"\b(?:sample|specimen)\s+(?:case|report)\b|\bacademic\s+use\b|"
    r"\b(?:demo|training|template)\s+(?:case|report)\b",
    re.IGNORECASE,
)


def contains_sample_report_marker(value: str) -> bool:
    return bool(_SAMPLE_REPORT_MARKER.search(value))


def _normalize_text(value: str) -> str:
    normalized = unicodedata.normalize("NFKC", value).casefold()
    return re.sub(r"\s+", " ", re.sub(r"[^\w]+", " ", normalized)).strip()


def _condition_candidate(value: Any) -> Optional[dict[str, str]]:
    if not isinstance(value, str):
        return None

    raw_line = " ".join(value.strip().split()).splitlines()[0].strip(" \t:;,.")
    if contains_sample_report_marker(raw_line):
        return None
    # Strip pipe-separated or em-dash/double-dash trailing banner metadata
    label = re.split(r"\s*(?:\||—|--)\s*", raw_line, maxsplit=1)[0].strip(" \t:;,.-")
    if not label or len(label) > 120:
        return None
    normalized = _normalize_text(label)
    if not normalized:
        return None

    if re.search(
        r"\b(?:rule out|r o|suspected|possible|query|no evidence of|no evidence for|no acute|"
        r"negative for|unremarkable|normal study|within normal limits)\b",
        normalized,
    ):
        return None

    prefixes = (
        "previously documented ",
        "documented ",
        "known case of ",
        "case of ",
        "history of ",
        "follow up for ",
        "followup for ",
        "follow up of ",
        "followup of ",
        "known ",
    )
    while True:
        prefix = next((candidate for candidate in prefixes if normalized.startswith(candidate)), None)
        if prefix is None:
            break
        normalized = normalized[len(prefix):].strip()
        label = label[len(prefix):].strip()
    if not normalized:
        return None

    canonical = _ALIAS_TO_KEY.get(normalized)
    if canonical:
        key = f"known:{canonical}"
    else:
        if re.search(r"(?:,|;|/|\band\b)", normalized):
            return None
        slug = re.sub(r"[^\w]+", "-", normalized, flags=re.UNICODE).strip("-")
        if not slug or normalized in {"routine follow up", "screening", "general review"}:
            return None
        key = f"documented:{slug}"

    return {"condition_key": key, "condition_label": label}


def _labeled_text_condition(pages: list[Any]) -> Optional[dict[str, str]]:
    # 1. Same-line `Label: value` or `Label - value`
    for label in _LAB_LABELS:
        pattern = re.compile(
            rf"(?im)^[ \t]*{re.escape(label)}[ \t]*(?::|[-–])[ \t]*([^\r\n]+)"
        )
        for page in pages:
            text = page.get("text", "") if isinstance(page, dict) else getattr(page, "text", "")
            if not isinstance(text, str):
                continue
            for match in pattern.finditer(text):
                cand = _condition_candidate(match.group(1))
                if cand:
                    return cand

    # 2. Multiline PDF table cell: standalone `Label` line followed by 1-2 short value lines
    label_line_re = re.compile(
        rf"(?im)^[ \t]*(?:{'|'.join(re.escape(lbl) for lbl in _LAB_LABELS)})[ \t]*$"
    )
    stop_line_re = re.compile(
        r"(?im)^[ \t]*(?:patient\s+(?:name|id)|age|gender|date|department|report\s+type|test|sample|findings|impression|recommendation|\d+\.)"
    )
    for page in pages:
        text = page.get("text", "") if isinstance(page, dict) else getattr(page, "text", "")
        if not isinstance(text, str):
            continue
        lines = text.splitlines()
        for idx, raw_ln in enumerate(lines):
            if not label_line_re.match(raw_ln):
                continue
            collected: list[str] = []
            for nxt in lines[idx + 1 : idx + 4]:
                stripped = nxt.strip()
                if not stripped or stop_line_re.match(stripped):
                    break
                collected.append(stripped)
                cand = _condition_candidate(" ".join(collected))
                if cand and cand["condition_key"].startswith("known:"):
                    return cand
            if collected:
                cand = _condition_candidate(" ".join(collected))
                if cand:
                    return cand
    return None


def _explicit_followup_condition(pages: list[Any]) -> Optional[dict[str, str]]:
    pattern = re.compile(
        r"\bfollow[\s-]*up\s+(?:of|for)\s+([^\r\n,;]+)",
        re.IGNORECASE,
    )
    for page in pages:
        text = page.get("text", "") if isinstance(page, dict) else getattr(page, "text", "")
        if not isinstance(text, str):
            continue
        match = pattern.search(text)
        if match:
            candidate = _condition_candidate(match.group(1))
            if candidate:
                return candidate
    return None


def extract_documented_condition(
    *,
    pages: list[Any],
    structured_document: Optional[dict[str, Any]] = None,
) -> Optional[dict[str, str]]:
    """Extract one explicit diagnosis/indication; never infer a condition from test values."""
    sections = structured_document.get("sections", {}) if isinstance(structured_document, dict) else {}
    if isinstance(sections, dict):
        for field in _FIELD_NAMES:
            if field in sections and sections[field]:
                return _condition_candidate(sections[field])
    return _labeled_text_condition(pages) or _explicit_followup_condition(pages)
