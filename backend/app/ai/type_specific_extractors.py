"""
Type-specific structured extractors for non-laboratory medical reports.

Preserves original report statements verbatim and NEVER invents missing
measurements, diagnoses, dosages, or ECG waveforms.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Optional

from app.ai.followup_extractor import extract_followup_instructions
from app.ai.ocr_engine import OCRPageResult

# Common date matcher (DD-MM-YYYY, YYYY-MM-DD, 15 Jan 2027)
_DATE_RE = re.compile(
    r"\b(\d{4}[-/]\d{1,2}[-/]\d{1,2}|\d{1,2}[-/]\d{1,2}[-/]\d{4}|\d{1,2}\s+[A-Za-z]{3,9}\s+\d{4})\b",
    re.IGNORECASE,
)


@dataclass
class StructuredDocumentResult:
    category: str
    subtype: str
    report_date_text: Optional[str] = None
    facility_or_doctor: Optional[str] = None
    sections: dict[str, Any] = field(default_factory=dict)
    uncertain_fields: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    source_pages: list[int] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "category": self.category,
            "subtype": self.subtype,
            "report_date_text": self.report_date_text,
            "facility_or_doctor": self.facility_or_doctor,
            "sections": self.sections,
            "uncertain_fields": self.uncertain_fields,
            "warnings": self.warnings,
            "source_pages": self.source_pages,
        }


def _extract_labeled_section(text: str, start_labels: tuple[str, ...], stop_labels: tuple[str, ...]) -> Optional[str]:
    """
    Extract text following a section heading up to the next known section heading.
    Supports BOTH colon/dash headings ("FINDINGS: ...") AND standalone heading lines
    ("FINDINGS\\n..."), which PyMuPDF commonly emits for PDF radiology reports.
    """
    start_pat = "|".join(re.escape(lbl) for lbl in start_labels)
    stop_pat = "|".join(re.escape(lbl) for lbl in stop_labels)
    pattern = re.compile(
        rf"(?:^|\n)[ \t]*(?:{start_pat})(?:[ \t]*[:\-][ \t]*|[ \t]*\n+)(.+?)(?=(?:\n[ \t]*(?:{stop_pat})(?:[ \t]*[:\-]|[ \t]*(?:\n|$)))|\Z)",
        re.IGNORECASE | re.DOTALL,
    )
    m = pattern.search(text)
    if not m:
        return None
    cleaned = re.sub(r"[ \t]+\n", "\n", m.group(1)).strip()
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
    return cleaned if cleaned else None


def _extract_inline_value(text: str, labels: tuple[str, ...]) -> Optional[str]:
    """
    Extract single-line metadata value after a label, supporting both
    "Label: value" and PDF table two-line "Label\\nvalue" layouts.
    """
    pat = "|".join(re.escape(lbl) for lbl in labels)
    # 1. Same-line with colon/dash
    m = re.search(rf"(?:^|\n)[ \t]*(?:{pat})[ \t]*[:\-][ \t]*([^\n]+)", text, re.IGNORECASE)
    if m and m.group(1).strip():
        return m.group(1).strip()
    # 2. Standalone label line followed by value on next line (PDF table cell extraction)
    m2 = re.search(rf"(?:^|\n)[ \t]*(?:{pat})[ \t]*\n[ \t]*([^\n]+)", text, re.IGNORECASE)
    if m2 and m2.group(1).strip():
        return m2.group(1).strip()
    return None


def _extract_radiology_metadata_value(text: str, labels: tuple[str, ...], stop_tokens: tuple[str, ...] = ()) -> Optional[str]:
    val = _extract_inline_value(text, labels)
    if not val:
        return None
    # Trim trailing fused PDF table column labels like "TEST PATIENT — SAMPLE ONLY Report ID"
    for tok in stop_tokens:
        idx = val.lower().find(tok.lower())
        if idx > 0:
            val = val[:idx].strip(" -|:\t")
    return val or None


def _extract_date_by_labels(text: str, labels: tuple[str, ...]) -> Optional[str]:
    pat = "|".join(re.escape(lbl) for lbl in labels)
    m = re.search(rf"(?:{pat})\s*[:\-]?\s*([^\n]{{4,40}})", text, re.IGNORECASE)
    if m:
        d = _DATE_RE.search(m.group(1))
        if d:
            return d.group(1).strip()
    return None


def _extract_any_date(text: str) -> Optional[str]:
    m = _DATE_RE.search(text)
    return m.group(1).strip() if m else None


def _flag_low_ocr_confidence(pages: list[OCRPageResult], uncertain: list[str], warnings: list[str]) -> None:
    low_pages = [p.page_number for p in pages if p.confidence is not None and p.confidence < 65.0]
    if low_pages:
        uncertain.append("ocr_text_quality")
        warnings.append(
            f"Low OCR confidence detected on page(s) {', '.join(map(str, low_pages))}. "
            "Please verify extracted fields against the original document."
        )


def _extract_radiology(text: str, pages: list[OCRPageResult], subtype: str) -> StructuredDocumentResult:
    stop = (
        "modality", "study", "examination", "investigation", "body region", "region",
        "date", "exam date", "study date", "report date",
        "clinical indication", "indication", "history", "clinical history",
        "protocol", "technique", "contrast",
        "findings", "observations", "detailed findings",
        "impression", "conclusion", "opinion", "summary",
        "recommendations", "recommendation", "advice", "follow up", "follow-up",
        "reported by", "reporting clinician", "radiologist", "electronic signature",
        "testing note",
    )
    patient_name = _extract_radiology_metadata_value(
        text, ("patient name", "name"), stop_tokens=("report id", "patient id", "age")
    )
    patient_id = _extract_radiology_metadata_value(
        text, ("patient id", "mrn", "uhid"), stop_tokens=("report date", "study date", "age")
    )
    referring_clinician = _extract_radiology_metadata_value(
        text, ("referring\nclinician", "referring clinician", "referred by", "referring doctor"),
        stop_tokens=("modality", "study date", "report date"),
    )
    reporting_clinician = _extract_radiology_metadata_value(
        text, ("reporting clinician", "reported by", "radiologist", "consultant radiologist"),
        stop_tokens=("electronic signature", "testing note"),
    )

    modality = _extract_inline_value(text, ("modality", "study"))
    modality_map = {
        "ct_paranasal_sinuses": "CT",
        "ct_scan": "CT Scan",
        "mri": "MRI",
        "xray": "X-Ray",
        "ultrasound": "Ultrasound (USG)",
        "mammography": "Mammography",
        "other_imaging": "Imaging Study",
    }
    if not modality:
        modality = modality_map.get(subtype, "Imaging Study")

    investigation_name = _extract_labeled_section(text, ("examination", "investigation", "study"), stop)
    if not investigation_name and subtype == "ct_paranasal_sinuses":
        investigation_name = "CT Paranasal Sinuses"

    body_region = _extract_inline_value(text, ("body region", "region", "part examined", "area scanned"))
    if not body_region:
        m = re.search(
            r"\b(?:ct|mri|x[\s-]?ray|usg|ultrasound|mammogram)\s+(?:scan\s+)?(?:of\s+(?:the\s+)?)?(paranasal\s+sinuses?|brain|head|chest|thorax|abdomen(?:\s+and\s+pelvis)?|pelvis|kub|cervical\s+spine|lumbar\s+spine|spine|knee|shoulder|neck|thyroid|breast|liver|kidney)\b",
            text,
            re.IGNORECASE,
        )
        if m:
            body_region = m.group(1).strip().title()

    report_date = _extract_date_by_labels(text, ("report date", "study date", "exam date", "examination date", "date")) or _extract_any_date(text)
    indication = _extract_labeled_section(text, ("clinical indication", "indication", "clinical history", "history"), stop)
    technique = _extract_labeled_section(text, ("technique", "protocol", "contrast"), stop)
    findings = _extract_labeled_section(text, ("detailed findings", "findings", "observations"), stop)
    impression = _extract_labeled_section(text, ("impression", "conclusion", "opinion", "summary"), stop)
    recommendations = _extract_labeled_section(text, ("recommendations", "recommendation", "advice", "follow up", "follow-up"), stop)

    # Extract explicit follow-up instruction & date using the shared followup extractor
    follow_up_instruction: Optional[str] = None
    follow_up_date: Optional[str] = None
    fu_result = extract_followup_instructions(text)
    followups = fu_result[0] if isinstance(fu_result, tuple) else fu_result
    if followups:
        first_fu = followups[0]
        follow_up_instruction = first_fu.original_instruction
        if first_fu.resolved_date is not None:
            follow_up_date = first_fu.resolved_date.strftime("%d %B %Y")

    uncertain: list[str] = []
    warnings: list[str] = []
    if not findings:
        uncertain.append("findings")
    if not impression:
        uncertain.append("impression")
    if not findings and not impression:
        warnings.append("Structured radiology Findings/Impression headings were not clearly detected. Original text is preserved.")
    if not report_date:
        uncertain.append("examination_date")
    _flag_low_ocr_confidence(pages, uncertain, warnings)

    return StructuredDocumentResult(
        category="radiology",
        subtype=subtype,
        report_date_text=report_date,
        facility_or_doctor=reporting_clinician or referring_clinician,
        sections={
            "patient_name": patient_name,
            "patient_id": patient_id,
            "imaging_modality": modality,
            "investigation_name": investigation_name,
            "body_region": body_region,
            "examination_date": report_date,
            "report_date": report_date,
            "referring_clinician": referring_clinician,
            "reporting_clinician": reporting_clinician,
            "clinical_indication": indication,
            "protocol_technique": technique,
            "findings": findings,
            "impression": impression,
            "recommendations": recommendations,
            "follow_up_instruction": follow_up_instruction,
            "follow_up_date": follow_up_date,
        },
        uncertain_fields=uncertain,
        warnings=warnings,
        source_pages=[p.page_number for p in pages],
    )


def _extract_cardiology(text: str, pages: list[OCRPageResult], subtype: str) -> StructuredDocumentResult:
    stop = (
        "investigation", "study", "date", "exam date", "heart rate", "rhythm",
        "measurements", "observations", "findings", "interpretation", "conclusion",
        "impression", "recommendations", "advice", "follow up", "follow-up", "reported by", "cardiologist",
    )
    inv_map = {
        "ecg": "ECG / Electrocardiogram",
        "echo": "Echocardiogram (ECHO)",
        "tmt": "Treadmill Test (TMT)",
        "other_cardiac": "Cardiac Investigation",
    }
    inv_type = _extract_inline_value(text, ("investigation", "investigation type", "study")) or inv_map.get(subtype, "Cardiac Investigation")
    exam_date = _extract_date_by_labels(text, ("exam date", "date of test", "report date", "date")) or _extract_any_date(text)
    rhythm = _extract_inline_value(text, ("rhythm", "cardiac rhythm"))
    observations = _extract_labeled_section(text, ("observations", "findings", "measurements"), stop)
    interpretation = _extract_labeled_section(text, ("interpretation", "conclusion", "impression", "summary"), stop)
    recommendations = _extract_labeled_section(text, ("recommendations", "recommendation", "advice", "follow up", "follow-up"), stop)
    doctor = _extract_inline_value(text, ("reported by", "cardiologist", "consultant cardiologist"))

    # Capture only explicitly printed cardiac measurements with units
    measurements: list[dict[str, str]] = []
    meas_patterns = (
        ("Heart Rate", r"(?:heart\s+rate|hr)\s*[:=\-]?\s*(\d{2,3})\s*(bpm|/min)"),
        ("PR Interval", r"(?:pr\s+interval|pr)\s*[:=\-]?\s*(\d{2,3})\s*(ms)"),
        ("QRS Duration", r"(?:qrs\s+duration|qrs)\s*[:=\-]?\s*(\d{2,3})\s*(ms)"),
        ("QTc", r"(?:qt/qtc|qtc)\s*[:=\-]?\s*(?:\d{2,3}\s*/\s*)?(\d{2,3})\s*(ms)"),
        ("LVEF / Ejection Fraction", r"(?:lvef|ejection\s+fraction)\s*[:=\-]?\s*(\d{1,2}(?:\.\d+)?)\s*(%)"),
        ("Axis", r"(?:qrs\s+axis|axis)\s*[:=\-]?\s*([+\-]?\d{1,3})\s*(deg(?:rees)?|°)"),
    )
    for label, pat in meas_patterns:
        m = re.search(pat, text, re.IGNORECASE)
        if m:
            measurements.append({"name": label, "value": m.group(1), "unit": m.group(2)})

    uncertain: list[str] = []
    warnings: list[str] = [
        "Note: Text-based cardiac report extraction does not analyse raw ECG waveforms."
    ]
    if not interpretation and not observations:
        uncertain.append("interpretation")
    if not exam_date:
        uncertain.append("examination_date")
    _flag_low_ocr_confidence(pages, uncertain, warnings)

    return StructuredDocumentResult(
        category="cardiology",
        subtype=subtype,
        report_date_text=exam_date,
        facility_or_doctor=doctor,
        sections={
            "investigation_type": inv_type,
            "examination_date": exam_date,
            "rhythm": rhythm,
            "measurements": measurements,
            "observations": observations,
            "interpretation": interpretation,
            "recommendations": recommendations,
        },
        uncertain_fields=uncertain,
        warnings=warnings,
        source_pages=[p.page_number for p in pages],
    )


def _extract_pathology(text: str, pages: list[OCRPageResult], subtype: str) -> StructuredDocumentResult:
    stop = (
        "specimen", "specimen type", "sample", "collection date", "date", "gross",
        "gross description", "gross examination", "microscopic", "microscopic description",
        "microscopic examination", "findings", "histopathological findings", "diagnosis",
        "impression", "conclusion", "comments", "comment", "recommendations", "advice",
        "follow up", "follow-up", "reported by", "pathologist",
    )
    specimen = _extract_inline_value(text, ("specimen type", "specimen", "sample"))
    coll_date = _extract_date_by_labels(text, ("collection date", "received date", "report date", "date")) or _extract_any_date(text)
    gross = _extract_labeled_section(text, ("gross description", "gross examination", "gross"), stop)
    microscopic = _extract_labeled_section(text, ("microscopic description", "microscopic examination", "microscopic"), stop)
    findings = _extract_labeled_section(text, ("histopathological findings", "findings"), stop)
    diagnosis = _extract_labeled_section(text, ("diagnosis", "pathological diagnosis", "impression", "conclusion"), stop)
    comments = _extract_labeled_section(text, ("comments", "comment", "recommendations", "advice", "follow up", "follow-up"), stop)
    doctor = _extract_inline_value(text, ("reported by", "pathologist", "consultant pathologist"))

    uncertain: list[str] = []
    warnings: list[str] = []
    if not diagnosis and not microscopic and not gross:
        uncertain.append("pathology_sections")
        warnings.append("Structured pathology headings were not clearly detected. Original text is preserved verbatim.")
    if not specimen:
        uncertain.append("specimen_type")
    _flag_low_ocr_confidence(pages, uncertain, warnings)

    return StructuredDocumentResult(
        category="pathology",
        subtype=subtype,
        report_date_text=coll_date,
        facility_or_doctor=doctor,
        sections={
            "specimen_type": specimen,
            "collection_date": coll_date,
            "gross_description": gross,
            "microscopic_description": microscopic,
            "histopathological_findings": findings,
            "diagnosis_impression": diagnosis,
            "comments_recommendations": comments,
        },
        uncertain_fields=uncertain,
        warnings=warnings,
        source_pages=[p.page_number for p in pages],
    )


def _extract_prescription(text: str, pages: list[OCRPageResult]) -> StructuredDocumentResult:
    rx_date = _extract_date_by_labels(text, ("date", "prescribed on", "rx date")) or _extract_any_date(text)
    doctor = _extract_inline_value(text, ("doctor", "prescribed by", "physician", "dr"))
    if not doctor:
        m = re.search(r"\b(Dr\.?\s+[A-Z][A-Za-z\.]+(?:\s+[A-Z][A-Za-z]+)?)\b", text)
        if m:
            doctor = m.group(1).strip()

    # Extract printed medicine lines ONLY verbatim; never invent dosages or advise taking them
    med_line_re = re.compile(
        r"^(?:\d+[\.\)]\s*)?(?:Tab\.?|Tablet|Cap\.?|Capsule|Syp\.?|Syrup|Inj\.?|Drops?|Oint\.?|Cream|Inhaler)\s+.+",
        re.IGNORECASE,
    )
    strength_re = re.compile(r"\b(\d+(?:\.\d+)?\s*(?:mg|mcg|g|ml|iu|%))\b", re.IGNORECASE)
    medications: list[dict[str, Optional[str]]] = []
    for raw_ln in text.splitlines():
        ln = raw_ln.strip()
        if not ln:
            continue
        if med_line_re.match(ln):
            st_m = strength_re.search(ln)
            medications.append(
                {
                    "printed_line": ln,
                    "strength_as_printed": st_m.group(1) if st_m else None,
                    "instructions_as_written": ln,
                }
            )

    uncertain: list[str] = []
    warnings: list[str] = [
        "Prescription text is shown strictly as printed. Do not start, stop, or adjust medicines based on OCR output — always verify with your doctor or pharmacist."
    ]
    if not medications:
        uncertain.append("medications")
        warnings.append("Individual medicine lines could not be separated clearly (handwriting or layout). Original text is preserved.")
    _flag_low_ocr_confidence(pages, uncertain, warnings)

    return StructuredDocumentResult(
        category="prescription",
        subtype="prescription",
        report_date_text=rx_date,
        facility_or_doctor=doctor,
        sections={
            "prescribing_date": rx_date,
            "doctor_details": doctor,
            "medications_as_printed": medications,
        },
        uncertain_fields=uncertain,
        warnings=warnings,
        source_pages=[p.page_number for p in pages],
    )


def _extract_clinical_summary(text: str, pages: list[OCRPageResult], category: str, subtype: str) -> StructuredDocumentResult:
    stop = (
        "date of admission", "admission date", "doa", "date of discharge", "discharge date", "dod",
        "date", "clinical history", "history", "chief complaints", "history of present illness",
        "diagnosis", "final diagnosis", "provisional diagnosis", "pre-operative diagnosis",
        "post-operative diagnosis", "procedures", "procedure", "treatment", "course in hospital",
        "hospital course", "discharge instructions", "instructions", "follow up", "follow-up",
        "advice", "recommendations", "consultant", "doctor", "surgeon",
    )
    admission_date = _extract_date_by_labels(text, ("date of admission", "admission date", "doa"))
    discharge_date = _extract_date_by_labels(text, ("date of discharge", "discharge date", "dod"))
    visit_date = discharge_date or _extract_date_by_labels(text, ("report date", "visit date", "date")) or _extract_any_date(text)
    history = _extract_labeled_section(text, ("clinical history", "history of present illness", "chief complaints", "history"), stop)
    diagnosis = _extract_labeled_section(text, ("final diagnosis", "diagnosis", "provisional diagnosis", "post-operative diagnosis"), stop)
    procedures = _extract_labeled_section(text, ("procedures", "procedure", "treatment", "course in hospital", "hospital course"), stop)
    instructions = _extract_labeled_section(text, ("discharge instructions", "instructions"), stop)
    follow_up = _extract_labeled_section(text, ("follow up", "follow-up", "recommendations", "advice"), stop)
    doctor = _extract_inline_value(text, ("consultant", "doctor", "surgeon", "attending physician"))

    uncertain: list[str] = []
    warnings: list[str] = []
    if not diagnosis and not history and not procedures:
        uncertain.append("clinical_sections")
        warnings.append("Structured clinical headings were not clearly detected. Original text is preserved verbatim.")
    _flag_low_ocr_confidence(pages, uncertain, warnings)

    return StructuredDocumentResult(
        category=category,
        subtype=subtype,
        report_date_text=visit_date,
        facility_or_doctor=doctor,
        sections={
            "admission_date": admission_date,
            "discharge_date": discharge_date,
            "clinical_history": history,
            "diagnosis_as_documented": diagnosis,
            "procedures_and_treatment": procedures,
            "discharge_instructions": instructions,
            "follow_up_recommendations": follow_up,
        },
        uncertain_fields=uncertain,
        warnings=warnings,
        source_pages=[p.page_number for p in pages],
    )


def extract_structured_document(
    *,
    category: str,
    subtype: str,
    pages: list[OCRPageResult],
) -> StructuredDocumentResult:
    """Route non-laboratory documents to their dedicated type-specific extractor."""
    combined = "\n".join(p.text for p in pages if p.text and p.text.strip()).strip()
    if category == "radiology":
        return _extract_radiology(combined, pages, subtype)
    if category == "cardiology":
        return _extract_cardiology(combined, pages, subtype)
    if category == "pathology":
        return _extract_pathology(combined, pages, subtype)
    if category == "prescription":
        return _extract_prescription(combined, pages)
    if category in {"discharge_summary", "consultation_note", "operative_report", "other_clinical"}:
        return _extract_clinical_summary(combined, pages, category, subtype)

    # Unknown / unsupported — NEVER force into laboratory extraction
    uncertain: list[str] = ["report_category"]
    warnings: list[str] = [
        "This document type could not be identified reliably or is unsupported. "
        "Please select the correct report type if it is a medical report."
    ]
    _flag_low_ocr_confidence(pages, uncertain, warnings)
    return StructuredDocumentResult(
        category="unknown",
        subtype="unknown",
        report_date_text=_extract_any_date(combined),
        sections={"raw_text_preserved": True},
        uncertain_fields=uncertain,
        warnings=warnings,
        source_pages=[p.page_number for p in pages],
    )
