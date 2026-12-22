import calendar
import hashlib
import re
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from typing import Optional

_MONTH_MAP: dict[str, int] = {
    "jan": 1, "january": 1,
    "feb": 2, "february": 2,
    "mar": 3, "march": 3,
    "apr": 4, "april": 4,
    "may": 5,
    "jun": 6, "june": 6,
    "jul": 7, "july": 7,
    "aug": 8, "august": 8,
    "sep": 9, "sept": 9, "september": 9,
    "oct": 10, "october": 10,
    "nov": 11, "november": 11,
    "dec": 12, "december": 12,
}

# Sentences matching explicit follow-up / review / repeat-test / consultation cues
_FOLLOWUP_TRIGGER_RE = re.compile(
    r"\b(?:"
    r"follow[\s-]*up|review\s+(?:after|in|on|with|at|soon|later)|"
    r"re[\s-]*visit|revisit|recheck|re[\s-]*check|"
    r"repeat\s+(?:the\s+)?(?:[a-z0-9/\-\s]{0,30})?(?:test|tests|blood\s+test|lab|labs|cbc|panel|profile|scan|ct|mri|usg|ultrasound|x[\s-]?ray|ecg|echo|biopsy|investigation|screen|glucose|sugar|hba1c|tsh|lipid|creatinine|hemoglobin|vitamin)|"
    r"(?:advised|recommended)\s+(?:for\s+)?(?:[a-z0-9/\-\s]{0,35})?(?:follow[\s-]*up|review|repeat|scan|ct|mri|usg|ultrasound|x[\s-]?ray|ecg|echo|biopsy|consultation|endoscopy|colonoscopy|fnac)|"
    r"correlate\s+clinically|"
    r"return\s+(?:for|on|after|in|to)|"
    r"next\s+(?:visit|appointment|consultation|review|follow[\s-]*up)|"
    r"come\s+back\s+(?:after|in|on|for)|"
    r"consultation\s+on|"
    r"doctor[\s-]*(?:visit|review|follow[\s-]*up)"
    r")\b",
    re.IGNORECASE,
)

# Safety guard: exclude medication prescriptions / dosage lines
_PRESCRIPTION_EXCLUDE_RE = re.compile(
    r"\b(?:"
    r"\d+(?:\.\d+)?\s*(?:mg|mcg|ml|iu)|"
    r"take\s+\d+\s*(?:tablet|tablets|pill|pills|capsule|capsules|drops?)|"
    r"(?:twice|thrice|2\s*times|3\s*times)\s+(?:a\s+)?daily|"
    r"(?:bid|tid|qid|od|hs)\s+dosage|"
    r"antibiotic\s+course"
    r")\b",
    re.IGNORECASE,
)

# Anchor report date patterns in OCR text
_REPORT_DATE_RE = re.compile(
    r"(?:report\s*date|test\s*date|collection\s*date|sample\s*date|collected\s*on|reported\s*on|date)\s*[:\-]?\s*"
    r"(\d{4}[-/]\d{1,2}[-/]\d{1,2}|\d{1,2}[-/]\d{1,2}[-/]\d{4}|\d{1,2}\s+[A-Za-z]{3,9}\s+\d{4})",
    re.IGNORECASE,
)

# Explicit date inside an instruction sentence
_EXPLICIT_DATE_RE = re.compile(
    r"\b(\d{4}[-/]\d{1,2}[-/]\d{1,2}|\d{1,2}[-/]\d{1,2}[-/]\d{4}|\d{1,2}\s+[A-Za-z]{3,9}\s+\d{4}|[A-Za-z]{3,9}\s+\d{1,2},?\s+\d{4})\b",
    re.IGNORECASE,
)

# Relative interval inside an instruction sentence (supports ranges like "6-8 weeks")
_RELATIVE_INTERVAL_RE = re.compile(
    r"\b(?:after|in|within|around)\s+(\d{1,3}|a|an|one|two|three|four|six)(?:\s*[–\-]\s*\d{1,3})?\s+(day|days|week|weeks|month|months|year|years)\b",
    re.IGNORECASE,
)

# Headings or general educational/prognosis statements that are NOT actionable follow-up reminders
_NON_ACTIONABLE_FOLLOWUP_RE = re.compile(
    r"(?:^\s*\d+[.)]\s*follow[\s-]*up\b|"
    r"^\s*report\s+type\s*[:\-]|"
    r"^\s*follow[\s-]*up\s+(?:and\s+prognosis|recommendation|instructions?)\s*[:\-]?\s*$|"
    r"\b(?:help\s+control\s+symptoms|maintain\s+normal\s+body\s+functions|"
    r"can\s+usually\s+be\s+managed|is\s+usually\s+performed|"
    r"fictional|sample\s+document|software\s+testing)\b)",
    re.IGNORECASE,
)

_NUMBER_WORDS = {"a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "six": 6}

# Ambiguous timing cues
_AMBIGUOUS_TIME_RE = re.compile(
    r"\b(?:soon|later|as\s+needed|prn|periodically|occasionally|if\s+needed|next\s+month|next\s+week|few\s+(?:days|weeks|months))\b",
    re.IGNORECASE,
)

_DOCTOR_RE = re.compile(
    r"\b(Dr\.?\s+[A-Z][A-Za-z\.]+(?:\s+[A-Z][A-Za-z]+)?)\b"
)

_DEPT_RE = re.compile(
    r"\b(Cardiology|Endocrinology|Nephrology|Medicine|General\s+Medicine|Internal\s+Medicine|Pathology|Hematology|Haematology|Pediatrics|Paediatrics|Gynecology|Orthopedics|Neurology|Dermatology|ENT|Ophthalmology|OPD)\b",
    re.IGNORECASE,
)

_TEST_KEYWORDS: tuple[tuple[str, str], ...] = (
    ("hba1c", "HbA1c"),
    ("hemoglobin", "Hemoglobin"),
    ("haemoglobin", "Hemoglobin"),
    ("cbc", "CBC"),
    ("complete blood count", "CBC"),
    ("blood glucose", "Blood Glucose"),
    ("fasting glucose", "Fasting Glucose"),
    ("blood sugar", "Blood Sugar"),
    ("glucose", "Glucose"),
    ("lipid profile", "Lipid Profile"),
    ("cholesterol", "Cholesterol"),
    ("thyroid", "Thyroid Profile"),
    ("tsh", "TSH"),
    ("creatinine", "Creatinine"),
    ("kidney function", "Kidney Function Test"),
    ("liver function", "Liver Function Test"),
    ("vitamin d", "Vitamin D"),
    ("vitamin b12", "Vitamin B12"),
    ("platelet", "Platelets"),
    ("wbc", "WBC"),
    ("rbc", "RBC"),
    ("blood test", "Blood Test"),
    ("ct scan", "CT Scan"),
    ("mri", "MRI Scan"),
    ("ultrasound", "Ultrasound (USG)"),
    ("usg", "Ultrasound (USG)"),
    ("x-ray", "X-Ray"),
    ("mammogram", "Mammography"),
    ("ecg", "ECG"),
    ("echo", "Echocardiogram"),
    ("biopsy", "Biopsy"),
    ("fnac", "FNAC / Cytology"),
)


@dataclass(frozen=True)
class ExtractedFollowUpInstruction:
    title: str
    description: str
    reminder_type: str  # doctor_follow_up | lab_recheck | appointment
    related_test: Optional[str]
    doctor_or_department: Optional[str]
    original_instruction: str
    resolved_date: Optional[datetime]
    relative_interval_text: Optional[str]
    extraction_confidence: float
    needs_confirmation: bool
    ambiguity_reason: Optional[str]
    fingerprint: str


def _add_months(src: date, months: int) -> date:
    month_idx = src.month - 1 + months
    year = src.year + month_idx // 12
    month = month_idx % 12 + 1
    day = min(src.day, calendar.monthrange(year, month)[1])
    return date(year, month, day)


def _parse_date_token(token: str) -> Optional[date]:
    raw = " ".join(token.strip().replace(",", "").split())
    # YYYY-MM-DD or YYYY/MM/DD
    m = re.fullmatch(r"(\d{4})[-/](\d{1,2})[-/](\d{1,2})", raw)
    if m:
        y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
        try:
            return date(y, mo, d)
        except ValueError:
            return None

    # DD-MM-YYYY or DD/MM/YYYY (Indian clinical report convention)
    m = re.fullmatch(r"(\d{1,2})[-/](\d{1,2})[-/](\d{4})", raw)
    if m:
        a, b, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
        if b > 12 and a <= 12:
            mo, d = a, b
        else:
            d, mo = a, b
        try:
            return date(y, mo, d)
        except ValueError:
            return None

    # 15 Jan 2027
    m = re.fullmatch(r"(\d{1,2})\s+([A-Za-z]{3,9})\s+(\d{4})", raw)
    if m:
        d = int(m.group(1))
        mo = _MONTH_MAP.get(m.group(2).lower())
        y = int(m.group(3))
        if mo:
            try:
                return date(y, mo, d)
            except ValueError:
                return None

    # Jan 15 2027
    m = re.fullmatch(r"([A-Za-z]{3,9})\s+(\d{1,2})\s+(\d{4})", raw)
    if m:
        mo = _MONTH_MAP.get(m.group(1).lower())
        d = int(m.group(2))
        y = int(m.group(3))
        if mo:
            try:
                return date(y, mo, d)
            except ValueError:
                return None
    return None


def detect_report_anchor_date(text: str) -> Optional[date]:
    """Find an explicit report/test/collection date to anchor relative intervals."""
    for match in _REPORT_DATE_RE.finditer(text):
        parsed = _parse_date_token(match.group(1))
        if parsed and 2000 <= parsed.year <= 2100:
            return parsed
    return None


def _split_candidate_lines(text: str) -> list[str]:
    """Split extracted report text into individual readable instruction lines/sentences."""
    cleaned = text.replace("\r\n", "\n").replace("\r", "\n")
    chunks: list[str] = []
    for line in cleaned.split("\n"):
        line = " ".join(line.strip().split())
        if not line or line.startswith("--- Page "):
            continue
        # Further split long paragraphs on sentence boundaries while avoiding Dr. abbreviations
        parts = re.split(r"(?<!\bDr)(?<!\bMr)(?<!\bMrs)(?<!\bMs)\.\s+(?=[A-Z0-9])", line)
        for p in parts:
            s = p.strip().rstrip(";").strip()
            if len(s) >= 8:
                chunks.append(s)
    return chunks


def _detect_related_test(sentence_lower: str) -> Optional[str]:
    for kw, canonical in _TEST_KEYWORDS:
        if re.search(rf"\b{re.escape(kw)}\b", sentence_lower):
            return canonical
    return None


def _detect_follow_up_type(sentence_lower: str, related_test: Optional[str]) -> str:
    if any(k in sentence_lower for k in ("repeat", "recheck", "re-check", "re-test")) or related_test:
        return "lab_recheck"
    if any(k in sentence_lower for k in ("appointment", "consultation", "opd")):
        return "appointment"
    return "doctor_follow_up"


def _compute_fingerprint(
    *,
    original_instruction: str,
    follow_up_type: str,
    related_test: Optional[str],
    resolved_date: Optional[datetime],
) -> str:
    norm_text = re.sub(r"[^a-z0-9]+", " ", original_instruction.lower()).strip()
    date_part = resolved_date.date().isoformat() if resolved_date else "ambiguous"
    raw = f"{follow_up_type}|{related_test or ''}|{date_part}|{norm_text}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def extract_followup_instructions(
    text: str,
    *,
    anchor_date: Optional[date] = None,
) -> tuple[list[ExtractedFollowUpInstruction], Optional[date]]:
    """
    Extract ONLY explicit doctor-provided or report-documented follow-up instructions.
    Never invents follow-up dates from abnormal lab values and never creates medication schedules.
    """
    if not text or not text.strip():
        return [], anchor_date

    resolved_anchor = anchor_date or detect_report_anchor_date(text)
    seen_fps: set[str] = set()
    results: list[ExtractedFollowUpInstruction] = []

    for sentence in _split_candidate_lines(text):
        if _NON_ACTIONABLE_FOLLOWUP_RE.search(sentence):
            continue
        if len(sentence.split()) < 4:
            continue
        if not _FOLLOWUP_TRIGGER_RE.search(sentence):
            continue
        if _PRESCRIPTION_EXCLUDE_RE.search(sentence):
            continue

        s_lower = sentence.lower()
        related_test = _detect_related_test(s_lower)
        follow_up_type = _detect_follow_up_type(s_lower, related_test)

        doc_match = _DOCTOR_RE.search(sentence)
        dept_match = _DEPT_RE.search(sentence)
        doctor_or_dept: Optional[str] = None
        if doc_match and dept_match:
            doctor_or_dept = f"{doc_match.group(1).strip()} ({dept_match.group(1).strip()})"
        elif doc_match:
            doctor_or_dept = doc_match.group(1).strip()
        elif dept_match:
            doctor_or_dept = dept_match.group(1).strip()

        resolved_dt: Optional[datetime] = None
        rel_text: Optional[str] = None
        needs_confirmation = False
        ambiguity_reason: Optional[str] = None
        confidence = 0.85

        # 1. Explicit calendar date takes precedence
        explicit_date_obj: Optional[date] = None
        for dm in _EXPLICIT_DATE_RE.finditer(sentence):
            parsed = _parse_date_token(dm.group(1))
            if parsed and 2000 <= parsed.year <= 2100:
                explicit_date_obj = parsed
                break

        if explicit_date_obj is not None:
            resolved_dt = datetime(
                explicit_date_obj.year,
                explicit_date_obj.month,
                explicit_date_obj.day,
                9,
                0,
                tzinfo=timezone.utc,
            )
            confidence = 0.94
        else:
            # 2. Relative interval (resolved ONLY when report anchor date is reliable)
            rel_match = _RELATIVE_INTERVAL_RE.search(sentence)
            if rel_match:
                raw_num = rel_match.group(1).lower()
                qty = int(raw_num) if raw_num.isdigit() else _NUMBER_WORDS.get(raw_num, 0)
                unit = rel_match.group(2).lower()
                rel_text = f"{qty} {unit}"
                if qty > 0 and resolved_anchor is not None:
                    if unit.startswith("day"):
                        target = resolved_anchor + timedelta(days=qty)
                    elif unit.startswith("week"):
                        target = resolved_anchor + timedelta(weeks=qty)
                    elif unit.startswith("month"):
                        target = _add_months(resolved_anchor, qty)
                    else:
                        target = _add_months(resolved_anchor, qty * 12)
                    resolved_dt = datetime(target.year, target.month, target.day, 9, 0, tzinfo=timezone.utc)
                    confidence = 0.88
                else:
                    needs_confirmation = True
                    confidence = 0.62
                    ambiguity_reason = (
                        f"Relative interval '{rel_text}' found without a reliable report date to calculate the exact due date."
                    )
            elif _AMBIGUOUS_TIME_RE.search(sentence):
                needs_confirmation = True
                confidence = 0.55
                ambiguity_reason = "Follow-up timing in the report is ambiguous and requires patient confirmation."
            else:
                # General follow-up statement with no explicit date or interval:
                # keep in report explanation recommendations, do NOT create a scheduled reminder.
                continue

        # Construct crisp title
        if follow_up_type == "lab_recheck" and related_test:
            title = f"Repeat {related_test}"
        elif follow_up_type == "lab_recheck":
            title = "Repeat lab investigation"
        elif doctor_or_dept:
            title = f"Follow-up with {doctor_or_dept}"
        else:
            title = "Doctor follow-up review"

        if len(title) > 250:
            title = title[:247] + "..."

        desc_parts = [f"Extracted from report instruction: \"{sentence[:420]}\""]
        if ambiguity_reason:
            desc_parts.append(f"Note: {ambiguity_reason}")
        description = " ".join(desc_parts)

        fp = _compute_fingerprint(
            original_instruction=sentence,
            follow_up_type=follow_up_type,
            related_test=related_test,
            resolved_date=resolved_dt,
        )
        if fp in seen_fps:
            continue
        seen_fps.add(fp)

        results.append(
            ExtractedFollowUpInstruction(
                title=title,
                description=description,
                reminder_type=follow_up_type,
                related_test=related_test,
                doctor_or_department=doctor_or_dept,
                original_instruction=sentence[:600],
                resolved_date=resolved_dt,
                relative_interval_text=rel_text,
                extraction_confidence=confidence,
                needs_confirmation=needs_confirmation,
                ambiguity_reason=ambiguity_reason,
                fingerprint=fp,
            )
        )

    return results, resolved_anchor
