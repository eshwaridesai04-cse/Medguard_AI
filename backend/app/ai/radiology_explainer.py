"""
Calm, patient-friendly, non-diagnostic explainer for Radiology / Imaging reports.

Uses ONLY the extracted radiology sections (Findings, Impression, Recommendations,
Technique, Report Date, Follow-up Date). Never invents missing findings or diagnoses.
"""

from __future__ import annotations

import re
from typing import Any, Optional

# Plain-English radiology glossary (matched only when the term actually appears in the report)
_RADIOLOGY_TERMS: tuple[tuple[str, str, str], ...] = (
    (
        r"\bparanasal\s+sinuses?\b",
        "Paranasal Sinuses",
        "Air-filled spaces inside the bones of your face around your nose, forehead, and cheeks (frontal, ethmoid, sphenoid, and maxillary sinuses).",
    ),
    (
        r"\bwell\s+aerated\b",
        "Well Aerated",
        "The sinus spaces are clear and filled normally with air, which is usually a reassuring sign.",
    ),
    (
        r"\bmucosal\s+thickening\b",
        "Mucosal Thickening",
        "Swelling or thickening of the soft lining inside the sinuses — often checked for sinus irritation or inflammation.",
    ),
    (
        r"\bair[\s-]?fluid\s+level\b",
        "Air-Fluid Level",
        "A flat line where fluid sits inside an air-filled sinus space, sometimes seen when fluid builds up during sinus infection.",
    ),
    (
        r"\bosteomeatal\s+units?\b",
        "Osteomeatal Units",
        "Small natural drainage pathways that help your sinuses stay clear. 'Patent' means these passages appear open.",
    ),
    (
        r"\bnasal\s+septum\b",
        "Nasal Septum",
        "The thin wall of bone and cartilage separating the left and right sides of your nose. A mild deviation (slight curve) is very common.",
    ),
    (
        r"\bopacification\b",
        "Opacification",
        "Areas in a sinus that look cloudy or filled instead of clear air on a CT scan.",
    ),
    (
        r"\bosseous\s+lesion\b",
        "Osseous Lesion",
        "An abnormal spot or damage in the bone. 'No destructive osseous lesion' means no bone damage was seen.",
    ),
    (
        r"\borbital\s+contents?\b",
        "Orbital Contents",
        "The tissues inside the eye sockets surrounding the eyes. 'Unremarkable' means they look normal on the scan.",
    ),
    (
        r"\bcoronal\s+and\s+sagittal\s+reformatted\b",
        "Coronal & Sagittal Reformatted Images",
        "Extra front-facing and side-view pictures rebuilt by the computer from the main scan slices so the doctor can see better detail.",
    ),
    (
        r"\bwithout\s+intravenous\s+contrast\b",
        "Without Intravenous Contrast",
        "The scan was done without injecting a special dye into a vein.",
    ),
    (
        r"\bcostophrenic\s+angles?\b",
        "Costophrenic Angles",
        "The lower side corners of the lungs seen on a chest X-ray; 'sharp' usually means no fluid is collecting there.",
    ),
    (
        r"\bconsolidation\b",
        "Consolidation",
        "Lung tissue that looks denser on a scan because air spaces are filled with fluid or inflammation.",
    ),
    (
        r"\bpleural\s+effusion\b",
        "Pleural Effusion",
        "Fluid collecting in the thin space around the lungs.",
    ),
    (
        r"\bechotexture\b",
        "Echotexture",
        "How uniform or patterned an organ looks on an ultrasound scan.",
    ),
    (
        r"\bhyperintense|hypointense\b",
        "Hyperintense / Hypointense",
        "MRI terms describing whether a tissue looks brighter or darker than surrounding areas on a specific scan sequence.",
    ),
    (
        r"\bdisc\s+bulge\b",
        "Disc Bulge",
        "A spinal cushion (disc) slightly protruding outward from its usual boundary.",
    ),
    (
        r"\bcardiothoracic\s+ratio\b",
        "Cardiothoracic Ratio",
        "A measurement comparing the width of the heart to the width of the chest on an X-ray to check overall heart size.",
    ),
    (
        r"\blung\s+fields?\b",
        "Lung Fields",
        "The areas of the lungs visible on a chest X-ray or CT scan. 'Clear' means no obvious shadow or fluid was seen.",
    ),
    (
        r"\bmidline\s+shift\b",
        "Midline Shift",
        "Whether the center structures of the brain sit evenly in place. 'No midline shift' is a reassuring observation.",
    ),
    (
        r"\bhemorrhage\b",
        "Hemorrhage",
        "Bleeding inside tissue or a body space. 'No acute hemorrhage' means no sudden bleeding was seen on the scan.",
    ),
    (
        r"\bstenosis\b",
        "Stenosis",
        "Narrowing of a passage, blood vessel, or valve.",
    ),
    (
        r"\bfocal\s+lesion\b",
        "Focal Lesion",
        "A specific small area of tissue that looks different from the surrounding organ.",
    ),
    (
        r"\bspondylosis|spondylotic\b",
        "Spondylosis",
        "General age-related wear and tear of the spine bones and discs.",
    ),
    (
        r"\bhyperechoic|hypoechoic|anechoic\b",
        "Hyperechoic / Hypoechoic / Anechoic",
        "Ultrasound descriptions comparing brightness of an area to surrounding tissue (brighter, darker, or fluid-like).",
    ),
    (
        r"\bbi[\s-]?rads\b",
        "BI-RADS",
        "A standard scoring system doctors use on mammograms to describe findings clearly and guide follow-up.",
    ),
    (
        r"\bcorrelate\s+clinically\b",
        "Correlate Clinically",
        "A standard note reminding your doctor to read this scan together with your symptoms and physical exam.",
    ),
    (
        r"\bsinus\s+rhythm\b",
        "Sinus Rhythm",
        "The heart's normal electrical beating pattern starting from its natural pacemaker.",
    ),
    (
        r"\bejection\s+fraction|lvef\b",
        "Ejection Fraction (LVEF)",
        "The percentage of blood the heart's main pumping chamber pushes out with each beat.",
    ),
    (
        r"\bregurgitation\b",
        "Regurgitation",
        "A small backward leak through a heart valve when it closes.",
    ),
    (
        r"\bmalignancy|benign\b",
        "Benign vs Malignancy",
        "'Benign' means non-cancerous; 'no malignancy seen' means no cancer cells were found in the examined sample.",
    ),
    (
        r"\bchronic\s+inflammation\b",
        "Chronic Inflammation",
        "Long-lasting mild irritation or immune response in a tissue sample seen under a microscope.",
    ),
)


def _extract_observations(findings: Optional[str], impression: Optional[str]) -> list[str]:
    source = " ".join(part for part in [impression or "", findings or ""] if part.strip())
    if not source:
        return []
    raw_sentences = re.split(r"(?<=[.!?])\s+|\s+(?=\d+\.\s+)", source)
    observations: list[str] = []
    seen: set[str] = set()
    for sent in raw_sentences:
        cleaned = re.sub(r"^\d+\.\s*", "", sent).strip()
        if len(cleaned) < 12:
            continue
        key = cleaned.lower()
        if key in seen:
            continue
        seen.add(key)
        observations.append(cleaned)
        if len(observations) >= 6:
            break
    return observations


def _simplify_radiology_text(text: Optional[str]) -> str:
    if not text or not text.strip():
        return "This section was not clearly detected in the uploaded report text."
    s = " ".join(text.split())
    replacements = (
        (r"\bno significant\b", "no notable"),
        (r"\bwell aerated\b", "clear and filled normally with air"),
        (r"\bappear patent\b", "appear open for normal drainage"),
        (r"\bunremarkable\b", "normal-looking / without concerning change"),
        (r"\bmild deviation to the left\b", "slight natural bend toward the left side"),
        (r"\bmild leftward deviation\b", "slight bend toward the left side"),
        (r"\bno destructive osseous lesion\b", "no bone damage"),
        (r"\bno acute hemorrhage\b", "no sudden bleeding"),
        (r"\bno focal consolidation\b", "no localized lung patch"),
    )
    for pat, rep in replacements:
        s = re.sub(pat, rep, s, flags=re.IGNORECASE)
    return s


def build_radiology_patient_summary(
    *,
    subtype_label: str,
    sections: dict[str, Any],
    raw_text: str = "",
    language: str = "en",
) -> dict[str, Any]:
    """Build a calm, grounded radiology summary in English, Kannada, or Hindi using ONLY extracted document text."""
    findings = sections.get("findings") or ""
    impression = sections.get("impression") or ""
    recommendations = sections.get("recommendations") or ""
    investigation_name = (
        sections.get("investigation_name")
        or sections.get("imaging_modality")
        or subtype_label
    )
    report_date = sections.get("report_date") or sections.get("examination_date")
    follow_up_date = sections.get("follow_up_date")
    follow_up_instruction = sections.get("follow_up_instruction")

    combined_for_terms = " ".join(
        str(x)
        for x in [
            investigation_name,
            sections.get("protocol_technique") or "",
            findings,
            impression,
            recommendations,
            raw_text,
        ]
        if x
    )

    glossary: list[dict[str, str]] = []
    for pattern, term, explanation in _RADIOLOGY_TERMS:
        if re.search(pattern, combined_for_terms, re.IGNORECASE):
            glossary.append({"term": term, "plain_meaning": explanation})

    observations = _extract_observations(findings, impression)

    simple_findings = _simplify_radiology_text(findings)
    simple_impression = _simplify_radiology_text(impression)

    if language == "kn":
        date_part = f" ({report_date})" if report_date else ""
        overview = (
            f"ಇದು {subtype_label} ರೇಡಿಯಾಲಜಿ ವರದಿಯಾಗಿದೆ{date_part}. "
            "ಈ ವರದಿಯ ಮುಖ್ಯ ತೀರ್ಮಾನ, ಕಂಡುಬಂದ ಅಂಶಗಳು ಮತ್ತು ವೈದ್ಯರ ಶಿಫಾರಸುಗಳನ್ನು ಕೆಳಗೆ ನೀಡಲಾಗಿದೆ. "
            "ದಯವಿಟ್ಟು ನಿಮ್ಮ ಮೂಲ ವರದಿಯನ್ನು ಅರ್ಹ ವೈದ್ಯರೊಂದಿಗೆ ಚರ್ಚಿಸಿ."
        )
        if not findings:
            simple_findings = "ಈ ವಿಭಾಗವು ಅಪ್‌ಲೋಡ್ ಮಾಡಿದ ವರದಿಯಲ್ಲಿ ಸ್ಪಷ್ಟವಾಗಿ ಕಂಡುಬಂದಿಲ್ಲ."
        else:
            simple_findings = (
                f"ವರದಿಯಲ್ಲಿ ದಾಖಲಾದ ಪ್ರಮುಖ ಅಂಶಗಳು ({subtype_label}): {simple_findings} "
                "(ಮೂಲ ಇಂಗ್ಲಿಷ್ ವರದಿಯ ಆಧಾರದ ಮೇಲೆ)."
            )
        if not impression:
            simple_impression = "ಈ ವಿಭಾಗವು ಅಪ್‌ಲೋಡ್ ಮಾಡಿದ ವರದಿಯಲ್ಲಿ ಸ್ಪಷ್ಟವಾಗಿ ಕಂಡುಬಂದಿಲ್ಲ."
        else:
            simple_impression = (
                f"ರೇಡಿಯಾಲಜಿಸ್ಟ್ ಅವರ ಮುಖ್ಯ ತೀರ್ಮಾನ: {simple_impression} "
                "(ಇದು ಅಂತಿಮ ರೋಗನಿರ್ಣಯವಲ್ಲ; ವೈದ್ಯರು ನಿಮ್ಮ ಲಕ್ಷಣಗಳೊಂದಿಗೆ ಪರಿಶೀಲಿಸುತ್ತಾರೆ)."
            )
        next_steps = []
        if recommendations:
            next_steps.append(f"ವರದಿಯ ಶಿಫಾರಸು: {recommendations.strip()}")
        if follow_up_date:
            next_steps.append(f"ವರದಿಯಲ್ಲಿ ಉಲ್ಲೇಖಿಸಿರುವ ಮುಂದಿನ ಭೇಟಿಯ ದಿನಾಂಕ: {follow_up_date}.")
        next_steps.append("ನಿಮ್ಮ ಮೂಲ ರೇಡಿಯಾಲಜಿ ವರದಿ ಮತ್ತು ಚಿತ್ರಗಳನ್ನು ವೈದ್ಯರಿಗೆ ತೋರಿಸಿ ಸಲಹೆ ಪಡೆಯಿರಿ.")
    elif language == "hi":
        date_part = f" ({report_date})" if report_date else ""
        overview = (
            f"यह एक {subtype_label} रेडियोलॉजी रिपोर्ट है{date_part}। "
            "इस रिपोर्ट का मुख्य निष्कर्ष, प्रमुख बातें और डॉक्टर की सलाह नीचे दी गई हैं। "
            "कृपया अपनी मूल रिपोर्ट को योग्य डॉक्टर के साथ साझा करें।"
        )
        if not findings:
            simple_findings = "यह भाग अपलोड की गई रिपोर्ट में स्पष्ट रूप से नहीं मिला।"
        else:
            simple_findings = (
                f"रिपोर्ट में दर्ज प्रमुख बातें ({subtype_label}): {simple_findings} "
                "(मूल अंग्रेजी रिपोर्ट के आधार पर)।"
            )
        if not impression:
            simple_impression = "यह भाग अपलोड की गई रिपोर्ट में स्पष्ट रूप से नहीं मिला।"
        else:
            simple_impression = (
                f"रेडियोलॉजिस्ट का मुख्य निष्कर्ष: {simple_impression} "
                "(यह अंतिम निदान नहीं है; डॉक्टर आपके लक्षणों के साथ इसे जांचेंगे)।"
            )
        next_steps = []
        if recommendations:
            next_steps.append(f"रिपोर्ट की सलाह: {recommendations.strip()}")
        if follow_up_date:
            next_steps.append(f"रिपोर्ट में लिखी फॉलो-अप तारीख: {follow_up_date}।")
        next_steps.append("कृपया अपनी मूल रेडियोलॉजी रिपोर्ट और स्कैन डॉक्टर को दिखाकर सलाह लें।")
    else:
        overview_parts = [f"This is a {subtype_label} radiology report"]
        if report_date:
            overview_parts.append(f"dated {report_date}")
        overview = " ".join(overview_parts) + "."
        if impression:
            overview += " The radiologist's main impression and findings are summarized calmly below in plain English."
        else:
            overview += " Please review the preserved report text below with your doctor."

        next_steps = []
        if recommendations:
            next_steps.append(f"From your report: {recommendations.strip()}")
        if follow_up_date:
            next_steps.append(f"Explicit follow-up date mentioned: {follow_up_date}.")
        next_steps.append(
            "Share the original radiology report and images with your referring doctor so they can interpret these findings alongside your symptoms."
        )

    return {
        "report_type_label": subtype_label,
        "investigation_name": investigation_name,
        "report_date": report_date,
        "patient_name": sections.get("patient_name"),
        "patient_id": sections.get("patient_id"),
        "referring_clinician": sections.get("referring_clinician"),
        "reporting_clinician": sections.get("reporting_clinician"),
        "clinical_indication": sections.get("clinical_indication"),
        "technique": sections.get("protocol_technique"),
        "findings_original": findings or None,
        "findings_simple": simple_findings,
        "impression_original": impression or None,
        "impression_simple": simple_impression,
        "important_observations": observations,
        "recommendations": recommendations or None,
        "follow_up_instruction": follow_up_instruction,
        "follow_up_date": follow_up_date,
        "terminology_glossary": glossary,
        "overview": overview,
        "suggested_next_steps": next_steps,
    }
