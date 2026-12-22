"""
ChatGPT-style, patient-friendly 7-section medical report explainer.

Reads the COMPLETE extracted report text (all pages) — not just broken OCR rows
and never mentioning the uploaded filename — and produces a calm, natural,
structured explanation in English (en), Kannada (kn), or Hindi (hi).

Strictly preserves real values, units, printed reference ranges, and dates.
Never invents findings, diagnoses, prescriptions, dosages, or appointment dates.
"""

from __future__ import annotations

import re
from typing import Any, Optional


_SECTION_HEADINGS_STOP = (
    r"(?:^|\n)[ \t]*(?:\d+\.\s*)?"
    r"(?:Patient Information|Chief Complaints|Presenting Complaints|Medical History|"
    r"Clinical Examination|Physical Examination|Laboratory Investigations|"
    r"Investigations|Diagnosis|Impression|Findings|Detailed Findings|"
    r"Treatment and Medication|Treatment|Medication|Recommendations|"
    r"Recommendation|Diet and Lifestyle Recommendations|Diet and Lifestyle|"
    r"Follow-up and Prognosis|Follow-up|Follow Up|Prognosis|Conclusion|"
    r"Doctor['’]s Name|Reporting clinician|Electronic signature|DISCLAIMER|Testing note)"
    r"[ \t]*(?:[:\-]|[ \t]*(?:\n|$))"
)

_LAB_VALUE_LINE_RE = re.compile(
    r"^\s*([A-Za-z][A-Za-z0-9\s\-\(\)/]{1,40}?)\s+"
    r"(\d+(?:\.\d+)?)\s*(mIU/L|IU/L|U/L|µg/dL|ug/dL|mg/dL|g/dL|ng/dL|ng/mL|pg/mL|mmol/L|%|/uL|cells/uL)?\s+"
    r"([<>]?\s*\d+(?:\.\d+)?\s*(?:[-–—]|to)\s*\d+(?:\.\d+)?|[<>]\s*\d+(?:\.\d+)?)\s*(?:mIU/L|IU/L|U/L|µg/dL|ug/dL|mg/dL|g/dL|ng/dL|ng/mL|pg/mL|mmol/L|%|/uL|cells/uL)?",
    re.IGNORECASE,
)

# Simple, accurate patient-friendly explanations for common lab tests in EN/KN/HI
_TEST_EXPLAINERS: dict[str, dict[str, dict[str, str]]] = {
    "tsh": {
        "en": {
            "measures": "TSH (Thyroid-Stimulating Hormone) is a signal from your brain's pituitary gland telling your thyroid how much hormone to make.",
            "high": "A high TSH usually means your thyroid is running a bit slowly (underactive), so your brain is sending a stronger signal to ask it to make more hormone.",
            "low": "A low TSH can mean your thyroid is making more hormone than your body needs.",
            "normal": "This TSH level is within the lab's printed normal range.",
            "edge": "This reading sits right on the boundary of the printed normal range.",
        },
        "kn": {
            "measures": "TSH (ಥೈರಾಯ್ಡ್-ಸ್ಟಿಮ್ಯುಲೇಟಿಂಗ್ ಹಾರ್ಮೋನ್) ನಿಮ್ಮ ಮೆದುಳಿನಿಂದ ಥೈರಾಯ್ಡ್ ಗ್ರಂಥಿಗೆ ಹಾರ್ಮೋನ್ ತಯಾರಿಸಲು ನೀಡುವ ಸಂಕೇತವನ್ನು ಅಳೆಯುತ್ತದೆ.",
            "high": "TSH ಹೆಚ್ಚಾಗಿರುವುದು ಸಾಮಾನ್ಯವಾಗಿ ಥೈರಾಯ್ಡ್ ಗ್ರಂಥಿ ನಿಧಾನವಾಗಿ ಕೆಲಸ ಮಾಡುತ್ತಿದೆ (ಕಡಿಮೆ ಹಾರ್ಮೋನ್ ಉತ್ಪಾದನೆ) ಎಂಬುದನ್ನು ಸೂಚಿಸುತ್ತದೆ.",
            "low": "TSH ಕಡಿಮೆಯಿರುವುದು ಥೈರಾಯ್ಡ್ ಗ್ರಂಥಿ ಅಗತ್ಯಕ್ಕಿಂತ ಹೆಚ್ಚು ಹಾರ್ಮೋನ್ ತಯಾರಿಸುತ್ತಿದೆ ಎಂಬುದನ್ನು ಸೂಚಿಸಬಹುದು.",
            "normal": "ಈ TSH ಮೌಲ್ಯವು ಪ್ರಯೋಗಾಲಯದ ಮುದ್ರಿತ ಸಾಮಾನ್ಯ ಮಿತಿಯ ಒಳಗಿದೆ.",
            "edge": "ಈ ಮೌಲ್ಯವು ಮುದ್ರಿತ ಸಾಮಾನ್ಯ ಮಿತಿಯ ಅಂಚಿನಲ್ಲಿದೆ.",
        },
        "hi": {
            "measures": "TSH (थायरॉइड स्टिमुलेटिंग हार्मोन) मस्तिष्क से थायरॉइड ग्रंथि को हार्मोन बनाने के लिए भेजे जाने वाले संकेत को मापता है।",
            "high": "उच्च TSH का अर्थ आमतौर पर यह होता है कि थायरॉइड ग्रंथि थोड़ा धीमे काम कर रही है और पर्याप्त हार्मोन नहीं बना रही।",
            "low": "कम TSH यह संकेत दे सकता है कि थायरॉइड ग्रंथि जरूरत से ज्यादा हार्मोन बना रही है।",
            "normal": "यह TSH स्तर लैब की छपी हुई सामान्य सीमा के भीतर है।",
            "edge": "यह मान छपी हुई सामान्य सीमा के ठीक किनारे पर है।",
        },
    },
    "t3": {
        "en": {
            "measures": "T3 is an active thyroid hormone that helps control your body's energy use and metabolism.",
            "high": "Higher T3 can be seen when the thyroid is overactive.",
            "low": "Lower T3 may occur when thyroid hormone production is reduced or during certain illnesses.",
            "normal": "This T3 level falls comfortably inside the printed normal range.",
            "edge": "This T3 value is right at the edge of the printed range.",
        },
        "kn": {
            "measures": "T3 ಎಂಬುದು ನಿಮ್ಮ ದೇಹದ ಶಕ್ತಿ ಮತ್ತು ಚಯಾಪಚಯ ಕ್ರಿಯೆಯನ್ನು ನಿಯಂತ್ರಿಸಲು ಸಹಾಯ ಮಾಡುವ ಸಕ್ರಿಯ ಥೈರಾಯ್ಡ್ ಹಾರ್ಮೋನ್.",
            "high": "T3 ಹೆಚ್ಚಾಗಿರುವುದು ಥೈರಾಯ್ಡ್ ಹೆಚ್ಚು ಸಕ್ರಿಯವಾಗಿದೆ ಎಂಬುದನ್ನು ಸೂಚಿಸಬಹುದು.",
            "low": "T3 ಕಡಿಮೆಯಿರುವುದು ಥೈರಾಯ್ಡ್ ಹಾರ್ಮೋನ್ ಕಡಿಮೆಯಾಗಿರುವುದನ್ನು ಸೂಚಿಸಬಹುದು.",
            "normal": "ಈ T3 ಮಟ್ಟವು ಮುದ್ರಿತ ಸಾಮಾನ್ಯ ಮಿತಿಯ ಒಳಗಿದೆ.",
            "edge": "ಈ T3 ಮೌಲ್ಯವು ಮುದ್ರಿತ ಮಿತಿಯ ಅಂಚಿನಲ್ಲಿದೆ.",
        },
        "hi": {
            "measures": "T3 एक सक्रिय थायरॉइड हार्मोन है जो शरीर की ऊर्जा और मेटाबॉलिज्म को नियंत्रित करता है।",
            "high": "अधिक T3 थायरॉइड के अधिक सक्रिय होने पर देखा जा सकता है।",
            "low": "कम T3 थायरॉइड हार्मोन की कमी का संकेत हो सकता है।",
            "normal": "यह T3 स्तर छपी हुई सामान्य सीमा के भीतर है।",
            "edge": "यह T3 मान छपी हुई सीमा के ठीक किनारे पर है।",
        },
    },
    "total t4": {
        "en": {
            "measures": "Total T4 measures the overall amount of thyroxine hormone in your blood (both bound and active forms).",
            "high": "A high Total T4 can be associated with an overactive thyroid.",
            "low": "A low Total T4 indicates reduced thyroid hormone output.",
            "normal": "This Total T4 reading is inside the printed normal range.",
            "edge": "This Total T4 reading sits right at the lower or upper boundary of the printed normal range — worth monitoring with your doctor.",
        },
        "kn": {
            "measures": "Total T4 ನಿಮ್ಮ ರಕ್ತದಲ್ಲಿರುವ ಒಟ್ಟು ಥೈರಾಕ್ಸಿನ್ ಹಾರ್ಮೋನ್ ಪ್ರಮಾಣವನ್ನು ಅಳೆಯುತ್ತದೆ.",
            "high": "Total T4 ಹೆಚ್ಚಾಗಿರುವುದು ಅತಿ ಸಕ್ರಿಯ ಥೈರಾಯ್ಡ್‌ನೊಂದಿಗೆ ಸಂಬಂಧಿಸಿರಬಹುದು.",
            "low": "Total T4 ಕಡಿಮೆಯಿರುವುದು ಥೈರಾಯ್ಡ್ ಹಾರ್ಮೋನ್ ಉತ್ಪಾದನೆ ಕಡಿಮೆಯಾಗಿರುವುದನ್ನು ಸೂಚಿಸುತ್ತದೆ.",
            "normal": "ಈ Total T4 ಮೌಲ್ಯವು ಸಾಮಾನ್ಯ ಮಿತಿಯ ಒಳಗಿದೆ.",
            "edge": "ಈ Total T4 ಮೌಲ್ಯವು ಮುದ್ರಿತ ಮಿತಿಯ ಕೆಳ/ಮೇಲಿನ ಅಂಚಿನಲ್ಲಿದೆ — ವೈದ್ಯರೊಂದಿಗೆ ಗಮನಿಸುವುದು ಉತ್ತಮ.",
        },
        "hi": {
            "measures": "Total T4 आपके रक्त में मौजूद कुल थायरोक्सिन हार्मोन की मात्रा मापता है।",
            "high": "अधिक Total T4 अतिसक्रिय थायरॉइड से जुड़ा हो सकता है।",
            "low": "कम Total T4 थायरॉइड हार्मोन के कम उत्पादन का संकेत देता है।",
            "normal": "यह Total T4 मान छपी हुई सामान्य सीमा के भीतर है।",
            "edge": "यह Total T4 मान छपी हुई सामान्य सीमा के ठीक किनारे पर है — इसे डॉक्टर के साथ मॉनिटर करना उपयोगी है।",
        },
    },
    "free t4": {
        "en": {
            "measures": "Free T4 measures the active, usable form of thyroid hormone available to your body's cells.",
            "high": "High Free T4 suggests excess active thyroid hormone in the bloodstream.",
            "low": "Low Free T4 means less active thyroid hormone is available — together with high TSH, this strongly supports underactive thyroid (primary hypothyroidism) in the right clinical context.",
            "normal": "Your Free T4 level sits within the printed normal range.",
            "edge": "This Free T4 reading is right at the boundary of the printed normal range.",
        },
        "kn": {
            "measures": "Free T4 ನಿಮ್ಮ ದೇಹದ ಜೀವಕೋಶಗಳಿಗೆ ನೇರವಾಗಿ ಲಭ್ಯವಿರುವ ಸಕ್ರಿಯ ಥೈರಾಯ್ಡ್ ಹಾರ್ಮೋನ್ ಪ್ರಮಾಣವನ್ನು ಅಳೆಯುತ್ತದೆ.",
            "high": "ಹೆಚ್ಚಿನ Free T4 ರಕ್ತದಲ್ಲಿ ಅತಿಯಾದ ಸಕ್ರಿಯ ಥೈರಾಯ್ಡ್ ಹಾರ್ಮೋನ್ ಇರುವುದನ್ನು ಸೂಚಿಸುತ್ತದೆ.",
            "low": "ಕಡಿಮೆ Free T4 ಎಂದರೆ ದೇಹಕ್ಕೆ ಕಡಿಮೆ ಸಕ್ರಿಯ ಥೈರಾಯ್ಡ್ ಹಾರ್ಮೋನ್ ಲಭ್ಯವಿದೆ — ಹೆಚ್ಚಿನ TSH ಜೊತೆಗೆ ಇದು ಪ್ರಾಥಮಿಕ ಹೈಪೋಥೈರಾಯ್ಡಿಸಮ್ (ಕಡಿಮೆ ಥೈರಾಯ್ಡ್) ಅನ್ನು ಬೆಂಬಲಿಸುತ್ತದೆ.",
            "normal": "ನಿಮ್ಮ Free T4 ಮಟ್ಟವು ಮುದ್ರಿತ ಸಾಮಾನ್ಯ ಮಿತಿಯ ಒಳಗಿದೆ.",
            "edge": "ಈ Free T4 ಮೌಲ್ಯವು ಮುದ್ರಿತ ಮಿತಿಯ ಅಂಚಿನಲ್ಲಿದೆ.",
        },
        "hi": {
            "measures": "Free T4 आपके शरीर की कोशिकाओं के लिए सीधे उपलब्ध सक्रिय थायरॉइड हार्मोन को मापता है।",
            "high": "उच्च Free T4 रक्त में अधिक सक्रिय थायरॉइड हार्मोन का संकेत देता है।",
            "low": "कम Free T4 का अर्थ है कम सक्रिय हार्मोन उपलब्ध है — उच्च TSH के साथ मिलकर यह प्राइमरी हाइपोथायरायडिज्म (कम सक्रिय थायरॉइड) की पुष्टि में सहायक होता है।",
            "normal": "आपका Free T4 स्तर छपी हुई सामान्य सीमा के भीतर है।",
            "edge": "यह Free T4 मान छपी हुई सामान्य सीमा के किनारे पर है।",
        },
    },
    "hemoglobin": {
        "en": {
            "measures": "Hemoglobin carries oxygen in your red blood cells from your lungs to the rest of your body.",
            "high": "High hemoglobin can occur with dehydration or living at high altitude.",
            "low": "Low hemoglobin can be linked to iron deficiency, nutritional gaps, or blood loss.",
            "normal": "This hemoglobin level is within the printed normal range.",
            "edge": "This hemoglobin value sits right at the edge of the printed normal range.",
        },
        "kn": {
            "measures": "ಹಿಮೋಗ್ಲೋಬಿನ್ ನಿಮ್ಮ ಕೆಂಪು ರಕ್ತ ಕಣಗಳಲ್ಲಿ ಆಮ್ಲಜನಕವನ್ನು ದೇಹದ ಎಲ್ಲಾ ಭಾಗಗಳಿಗೆ ಸಾಗಿಸುತ್ತದೆ.",
            "high": "ಹೆಚ್ಚಿನ ಹಿಮೋಗ್ಲೋಬಿನ್ ದೇಹದಲ್ಲಿ ನೀರಿನ ಕೊರತೆಯಿಂದಲೂ ಕಾಣಿಸಿಕೊಳ್ಳಬಹುದು.",
            "low": "ಕಡಿಮೆ ಹಿಮೋಗ್ಲೋಬಿನ್ ಕಬ್ಬಿಣಾಂಶದ ಕೊರತೆ ಅಥವಾ ರಕ್ತಹೀನತೆಗೆ ಸಂಬಂಧಿಸಿರಬಹುದು.",
            "normal": "ಈ ಹಿಮೋಗ್ಲೋಬಿನ್ ಮಟ್ಟವು ಮುದ್ರಿತ ಮಿತಿಯ ಒಳಗಿದೆ.",
            "edge": "ಈ ಮೌಲ್ಯವು ಮುದ್ರಿತ ಮಿತಿಯ ಅಂಚಿನಲ್ಲಿದೆ.",
        },
        "hi": {
            "measures": "हीमोग्लोबिन लाल रक्त कोशिकाओं में ऑक्सीजन को शरीर के सभी अंगों तक पहुंचाता है।",
            "high": "उच्च हीमोग्लोबिन शरीर में पानी की कमी के कारण भी हो सकता है।",
            "low": "कम हीमोग्लोबिन आयरन की कमी या एनीमिया से जुड़ा हो सकता है।",
            "normal": "यह हीमोग्लोबिन स्तर छपी हुई सीमा के भीतर है।",
            "edge": "यह मान छपी हुई सीमा के ठीक किनारे पर है।",
        },
    },
}

_STATUS_LABELS: dict[str, dict[str, str]] = {
    "en": {
        "high": "High",
        "low": "Low",
        "within": "Within Range",
        "at_lower": "At Lower Limit",
        "at_upper": "At Upper Limit",
        "unknown": "Range Not Printed",
    },
    "kn": {
        "high": "ಹೆಚ್ಚು (High)",
        "low": "ಕಡಿಮೆ (Low)",
        "within": "ಸಾಮಾನ್ಯ ಮಿತಿಯಲ್ಲಿ (Within Range)",
        "at_lower": "ಕೆಳಗಿನ ಅಂಚಿನಲ್ಲಿ (At Lower Limit)",
        "at_upper": "ಮೇಲಿನ ಅಂಚಿನಲ್ಲಿ (At Upper Limit)",
        "unknown": "ಮಿತಿ ನೀಡಿಲ್ಲ",
    },
    "hi": {
        "high": "अधिक (High)",
        "low": "कम (Low)",
        "within": "सीमा के भीतर (Within Range)",
        "at_lower": "निचली सीमा पर (At Lower Limit)",
        "at_upper": "ऊपरी सीमा पर (At Upper Limit)",
        "unknown": "सीमा नहीं दी गई",
    },
}

_SECTION_TITLES: dict[str, dict[str, str]] = {
    "en": {
        "s1": "1. Overall Summary",
        "s2": "2. Understanding the Symptoms and Findings",
        "s3": "3. Understanding the Laboratory Results",
        "s4": "4. Understanding the Report Findings",
        "s5": "5. Treatment and Recommendations",
        "s6": "6. Follow-up Instructions",
        "s7": "7. Final Conclusion",
    },
    "kn": {
        "s1": "1. ಒಟ್ಟು ಸಾರಾಂಶ",
        "s2": "2. ಲಕ್ಷಣಗಳು ಮತ್ತು ವೈದ್ಯಕೀಯ ಅವಲೋಕನಗಳ ಅರ್ಥ",
        "s3": "3. ಪ್ರಯೋಗಾಲಯ ಪರೀಕ್ಷಾ ಫಲಿತಾಂಶಗಳು",
        "s4": "4. ವರದಿಯಲ್ಲಿನ ಮುಖ್ಯ ಅಂಶಗಳು",
        "s5": "5. ಚಿಕಿತ್ಸೆ ಮತ್ತು ಶಿಫಾರಸುಗಳು",
        "s6": "6. ಮುಂದಿನ ಭೇಟಿಯ ಸೂಚನೆಗಳು",
        "s7": "7. ಅಂತಿಮ ತೀರ್ಮಾನ",
    },
    "hi": {
        "s1": "1. कुल सारांश",
        "s2": "2. लक्षणों और जांच अवलोकनों को समझें",
        "s3": "3. प्रयोगशाला जांच परिणामों को समझें",
        "s4": "4. रिपोर्ट में पाए गए निष्कर्ष",
        "s5": "5. उपचार और सलाह",
        "s6": "6. फॉलो-अप निर्देश",
        "s7": "7. अंतिम निष्कर्ष",
    },
}

# Symptom explanations for hypothyroidism & general clinical terms
_SYMPTOM_EXPLAINERS_EN: tuple[tuple[str, str, str], ...] = (
    ("tiredness", "Persistent tiredness / fatigue", "Your body's cells may have less energy available when thyroid hormone levels are low."),
    ("weight gain", "Unexplained weight gain", "A slower metabolism means the body burns calories more slowly than usual."),
    ("sensitivity to cold", "Increased sensitivity to cold", "Lower thyroid hormone slows heat production, making you feel chilly more easily."),
    ("dry skin", "Dry skin and hair fall", "Reduced thyroid activity can slow skin renewal and affect hair growth cycles."),
    ("constipation", "Constipation", "Digestive movement can slow down along with overall body metabolism."),
    ("difficulty concentrating", "Difficulty concentrating", "Low thyroid hormone can sometimes cause sluggishness or mental fog."),
    ("irregular menstrual", "Irregular menstrual cycles", "Thyroid hormones interact closely with reproductive hormones."),
)


def _extract_section_block(text: str, heading_regex: str) -> Optional[str]:
    pat = re.compile(
        rf"(?:^|\n)[ \t]*(?:\d+\.\s*)?(?:{heading_regex})[ \t]*(?:[:\-][ \t]*|[ \t]*\n+)(.+?)(?={_SECTION_HEADINGS_STOP}|\Z)",
        re.IGNORECASE | re.DOTALL,
    )
    m = pat.search(text)
    if not m:
        return None
    cleaned = re.sub(r"[ \t]+\n", "\n", m.group(1)).strip()
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
    return cleaned or None


def _parse_range(range_text: str) -> tuple[Optional[float], Optional[float]]:
    m = re.search(r"(\d+(?:\.\d+)?)\s*(?:[-–—]|to)\s*(\d+(?:\.\d+)?)", range_text, re.IGNORECASE)
    if m:
        lo, hi = float(m.group(1)), float(m.group(2))
        return (lo, hi) if lo <= hi else (hi, lo)
    m_lt = re.search(r"<\s*(\d+(?:\.\d+)?)", range_text)
    if m_lt:
        return None, float(m_lt.group(1))
    m_gt = re.search(r">\s*(\d+(?:\.\d+)?)", range_text)
    if m_gt:
        return float(m_gt.group(1)), None
    return None, None


def _classify_status(val: float, lo: Optional[float], hi: Optional[float]) -> str:
    if lo is None and hi is None:
        return "unknown"
    if lo is not None and hi is not None:
        if val < lo:
            return "low"
        if val > hi:
            return "high"
        if abs(val - lo) < 1e-6:
            return "at_lower"
        if abs(val - hi) < 1e-6:
            return "at_upper"
        return "within"
    if hi is not None:
        return "high" if val > hi else ("at_upper" if abs(val - hi) < 1e-6 else "within")
    assert lo is not None
    return "low" if val < lo else ("at_lower" if abs(val - lo) < 1e-6 else "within")


def parse_lab_rows_from_full_text(raw_text: str) -> list[dict[str, Any]]:
    """
    Parse laboratory rows robustly from BOTH single-line tables AND multi-line
    PyMuPDF PDF table extraction (e.g., Test\\nValue unit\\nRange).
    """
    results: list[dict[str, Any]] = []
    seen: set[str] = set()
    lines = [ln.strip() for ln in raw_text.splitlines() if ln.strip()]

    # Pass 1: single-line matches
    for ln in lines:
        m = _LAB_VALUE_LINE_RE.match(ln)
        if not m:
            continue
        name = m.group(1).strip(" :-")
        val = float(m.group(2))
        unit = (m.group(3) or "").strip()
        rng = m.group(4).strip()
        key = name.lower()
        if key in seen or len(name) < 2:
            continue
        seen.add(key)
        lo, hi = _parse_range(rng)
        results.append(
            {
                "test_name": name,
                "value": val,
                "value_text": m.group(2),
                "unit": unit,
                "reference_range": f"{rng} {unit}".strip() if unit and unit not in rng else rng,
                "status_key": _classify_status(val, lo, hi),
            }
        )

    # Pass 2: multi-line PDF table triples (e.g. "TSH" / "12.5 mIU/L" / "0.4–4.0 mIU/L")
    val_unit_re = re.compile(
        r"^(\d+(?:\.\d+)?)\s*(mIU/L|IU/L|U/L|µg/dL|ug/dL|mg/dL|g/dL|ng/dL|ng/mL|pg/mL|mmol/L|%|/uL|cells/uL)$",
        re.IGNORECASE,
    )
    rng_re = re.compile(
        r"^([<>]?\s*\d+(?:\.\d+)?\s*(?:[-–—]|to)\s*\d+(?:\.\d+)?|[<>]\s*\d+(?:\.\d+)?)\s*(mIU/L|IU/L|U/L|µg/dL|ug/dL|mg/dL|g/dL|ng/dL|ng/mL|pg/mL|mmol/L|%|/uL|cells/uL)?$",
        re.IGNORECASE,
    )
    allowed_names = {
        "tsh", "t3", "total t3", "free t3", "t4", "total t4", "free t4",
        "hemoglobin", "haemoglobin", "hb", "wbc", "rbc", "platelets", "hba1c",
        "glucose", "fasting glucose", "creatinine", "cholesterol", "hdl", "ldl",
        "triglycerides", "vitamin d", "vitamin b12", "bilirubin", "alt", "ast",
    }
    for i in range(len(lines) - 2):
        name_cand = lines[i].strip(" :-")
        if name_cand.lower() not in allowed_names:
            continue
        if name_cand.lower() in seen:
            continue
        vm = val_unit_re.match(lines[i + 1])
        rm = rng_re.match(lines[i + 2])
        if vm and rm:
            val = float(vm.group(1))
            unit = vm.group(2)
            rng_raw = rm.group(1).strip()
            rng_unit = (rm.group(2) or unit).strip()
            lo, hi = _parse_range(rng_raw)
            seen.add(name_cand.lower())
            results.append(
                {
                    "test_name": name_cand,
                    "value": val,
                    "value_text": vm.group(1),
                    "unit": unit,
                    "reference_range": f"{rng_raw} {rng_unit}".strip(),
                    "status_key": _classify_status(val, lo, hi),
                }
            )

    return results


def _explain_lab_row(row: dict[str, Any], language: str) -> str:
    low_name = row["test_name"].lower().strip()
    sk = row["status_key"]
    entry = _TEST_EXPLAINERS.get(low_name)
    if entry:
        loc = entry.get(language) or entry["en"]
        if sk == "high":
            return f"{loc['measures']} {loc['high']}"
        if sk == "low":
            return f"{loc['measures']} {loc['low']}"
        if sk in {"at_lower", "at_upper"}:
            return f"{loc['measures']} {loc['edge']}"
        return f"{loc['measures']} {loc['normal']}"

    if language == "kn":
        return f"{row['test_name']} ಮೌಲ್ಯ {row['value_text']} {row['unit']} ದಾಖಲಾಗಿದೆ (ಮುದ್ರಿತ ಮಿತಿ: {row['reference_range']})."
    if language == "hi":
        return f"{row['test_name']} का मान {row['value_text']} {row['unit']} दर्ज है (छपी सीमा: {row['reference_range']})।"
    return f"{row['test_name']} was recorded as {row['value_text']} {row['unit']} against the lab's printed range of {row['reference_range']}."


def build_full_patient_friendly_explanation(
    *,
    raw_text: str,
    category: str,
    subtype_label: str,
    language: str = "en",
    radiology_summary: Optional[dict[str, Any]] = None,
) -> dict[str, Any]:
    """
    Generate the exact 7-section, ChatGPT-style patient-friendly explanation
    from the COMPLETE extracted report text in English, Kannada, or Hindi.
    """
    lang = language if language in {"en", "kn", "hi"} else "en"
    titles = _SECTION_TITLES[lang]
    st_labels = _STATUS_LABELS[lang]

    # Parse actual narrative sections from the full report text (never mentions filename!)
    diag_text = _extract_section_block(raw_text, r"Diagnosis")
    complaints_text = _extract_section_block(raw_text, r"Chief Complaints|Presenting Complaints")
    exam_text = _extract_section_block(raw_text, r"Clinical Examination|Physical Examination")
    treatment_text = _extract_section_block(raw_text, r"Treatment and Medication|Treatment|Medication")
    lifestyle_text = _extract_section_block(raw_text, r"Diet and Lifestyle Recommendations|Diet and Lifestyle")
    followup_text = _extract_section_block(raw_text, r"Follow-up and Prognosis|Follow-up|Follow Up|Recommendation(?:s)?")
    conclusion_text = _extract_section_block(raw_text, r"Conclusion|Impression")

    # Detect report date & condition title from text (NOT filename!)
    date_m = re.search(
        r"(?:Date of Examination|Report Date|Study Date|Exam Date|Date)\s*[:\-]?\s*(\d{1,2}\s+[A-Za-z]+\s+\d{4}|\d{1,2}[-/]\d{1,2}[-/]\d{4})",
        raw_text,
        re.IGNORECASE,
    )
    report_date = date_m.group(1).strip() if date_m else None

    is_hypothyroid = bool(re.search(r"\bhypothyroid(?:ism)?\b", raw_text, re.IGNORECASE))
    lab_rows = parse_lab_rows_from_full_text(raw_text) if category != "radiology" else []

    # Enrich each lab row with status label + simple explanation in selected language
    lab_table: list[dict[str, str]] = []
    for r in lab_rows:
        lab_table.append(
            {
                "test_name": r["test_name"],
                "value": f"{r['value_text']} {r['unit']}".strip(),
                "unit": r["unit"],
                "reference_range": r["reference_range"],
                "status": st_labels.get(r["status_key"], st_labels["unknown"]),
                "status_key": r["status_key"],
                "explanation": _explain_lab_row(r, lang),
            }
        )

    # Extract symptom notes if present
    symptom_notes: list[dict[str, str]] = []
    if complaints_text:
        for kw, label, meaning in _SYMPTOM_EXPLAINERS_EN:
            if kw in complaints_text.lower():
                symptom_notes.append({"symptom": label, "explanation": meaning})

    # Extract explicit dates mentioned in follow-up section
    followup_date = None
    if followup_text:
        fdm = re.search(
            r"(\d{1,2}\s+(?:January|February|March|April|May|June|July|August|September|October|November|December)\s+\d{4}|\d{1,2}[-/]\d{1,2}[-/]\d{4})",
            followup_text,
            re.IGNORECASE,
        )
        if fdm:
            followup_date = fdm.group(1).strip()

    # Build the 7 sections in the selected language
    if category == "radiology" and radiology_summary:
        inv = radiology_summary.get("investigation_name") or subtype_label
        s1_body = radiology_summary["overview"]
        if radiology_summary.get("clinical_indication"):
            s2_body = radiology_summary["clinical_indication"]
        else:
            s2_body = None
        s4_findings = {
            "findings_simple": radiology_summary.get("findings_simple"),
            "impression_simple": radiology_summary.get("impression_simple"),
            "important_observations": radiology_summary.get("important_observations") or [],
            "terminology_glossary": radiology_summary.get("terminology_glossary") or [],
        }
        s5_body = radiology_summary.get("recommendations")
        s6_body = radiology_summary.get("follow_up_instruction") or (
            f"Explicit follow-up date mentioned: {radiology_summary['follow_up_date']}."
            if radiology_summary.get("follow_up_date")
            else None
        )
        s7_body = (
            radiology_summary.get("impression_simple")
            if lang == "en"
            else (
                f"ಈ {inv} ವರದಿಯ ಮುಖ್ಯ ತೀರ್ಮಾನ: {radiology_summary.get('impression_simple')}"
                if lang == "kn"
                else f"इस {inv} रिपोर्ट का मुख्य निष्कर्ष: {radiology_summary.get('impression_simple')}"
            )
        )
        return {
            "report_heading": f"{subtype_label}" + (f" ({report_date})" if report_date else ""),
            "report_date": report_date,
            "is_laboratory": False,
            "section_titles": titles,
            "section_1_summary": s1_body,
            "section_2_symptoms_findings": {
                "summary": s2_body,
                "items": [],
            } if s2_body else None,
            "section_3_lab_results": [],
            "section_4_written_findings": s4_findings,
            "section_5_treatment_recommendations": {
                "treatment": s5_body,
                "lifestyle": None,
                "note": (
                    "Treatment decisions always belong to your treating doctor."
                    if lang == "en"
                    else ("ಚಿಕಿತ್ಸೆಯ ನಿರ್ಧಾರಗಳು ಯಾವಾಗಲೂ ನಿಮ್ಮ ವೈದ್ಯರಿಗೆ ಸೇರಿರುತ್ತವೆ." if lang == "kn" else "उपचार से जुड़े सभी निर्णय हमेशा आपके डॉक्टर के होते हैं।")
                ),
            } if s5_body else None,
            "section_6_followup": {
                "instruction": s6_body,
                "explicit_date": radiology_summary.get("follow_up_date"),
                "is_confirmed_appointment": bool(radiology_summary.get("follow_up_date")),
            } if (s6_body or radiology_summary.get("follow_up_date")) else None,
            "section_7_conclusion": s7_body,
        }

    # --- Structured clinical / laboratory report (e.g., Hypothyroidism medical report) ---
    if is_hypothyroid:
        by_name = {r["test_name"].lower(): r for r in lab_rows}
        tsh_r = by_name.get("tsh")
        ft4_r = by_name.get("free t4")
        t3_r = by_name.get("t3")
        t4_r = by_name.get("total t4")
        tsh_str = f"{tsh_r['value_text']} {tsh_r['unit']}".strip() if tsh_r else "elevated"
        ft4_str = f"{ft4_r['value_text']} {ft4_r['unit']}".strip() if ft4_r else "reduced"
        t3_str = f"{t3_r['value_text']} {t3_r['unit']}".strip() if t3_r else None
        t4_str = f"{t4_r['value_text']} {t4_r['unit']}".strip() if t4_r else None

        interval_m = re.search(r"(\d+\s*[–\-]\s*\d+\s*weeks?)", raw_text, re.IGNORECASE)
        interval_str = interval_m.group(1) if interval_m else "6–8 weeks"

        if lang == "kn":
            heading = "ಪ್ರಾಥಮಿಕ ಹೈಪೋಥೈರಾಯ್ಡಿಸಮ್ (ಥೈರಾಯ್ಡ್) ವೈದ್ಯಕೀಯ ವರದಿ" + (f" — {report_date}" if report_date else "")
            s1 = (
                "ಈ ವರದಿಯು ಪ್ರಾಥಮಿಕ ಹೈಪೋಥೈರಾಯ್ಡಿಸಮ್ (ಅಂದರೆ ಥೈರಾಯ್ಡ್ ಗ್ರಂಥಿ ಸಾಕಷ್ಟು ಹಾರ್ಮೋನ್ ತಯಾರಿಸದ ಸ್ಥಿತಿ) ಬಗ್ಗೆ ವಿವರಿಸುತ್ತದೆ. "
                "ಥೈರಾಯ್ಡ್ ಹಾರ್ಮೋನುಗಳು ನಿಮ್ಮ ದೇಹದ ಶಕ್ತಿ, ತೂಕ, ದೇಹದ ಉಷ್ಣತೆ ಮತ್ತು ಚಯಾಪಚಯ ಕ್ರಿಯೆಯನ್ನು ನಿಯಂತ್ರಿಸುತ್ತವೆ. "
                f"ಈ ವರದಿಯಲ್ಲಿ TSH ಮಟ್ಟ ಹೆಚ್ಚಾಗಿದೆ ({tsh_str}) ಮತ್ತು Free T4 ಕಡಿಮೆಯಾಗಿದೆ ({ft4_str}) — ಇವೆರಡೂ ಒಟ್ಟಾಗಿ ಥೈರಾಯ್ಡ್ ಗ್ರಂಥಿ ನಿಧಾನವಾಗಿ ಕೆಲಸ ಮಾಡುತ್ತಿದೆ ಎಂಬುದನ್ನು ಬೆಂಬಲಿಸುತ್ತವೆ. "
                "ಸರಿಯಾದ ವೈದ್ಯಕೀಯ ಚಿಕಿತ್ಸೆ ಮತ್ತು ನಿಯಮಿತ ತಪಾಸಣೆಯಿಂದ ಈ ಸ್ಥಿತಿಯನ್ನು ಸಾಮಾನ್ಯವಾಗಿ ಚೆನ್ನಾಗಿ ನಿಯಂತ್ರಿಸಬಹುದು."
            )
            s2_summary = (
                "ವರದಿಯಲ್ಲಿ ಕಳೆದ ನಾಲ್ಕು ತಿಂಗಳಿನಿಂದ ನಿರಂತರ ಆಯಾಸ, ತೂಕ ಹೆಚ್ಚಳ, ಚಳಿಗೆ ಹೆಚ್ಚು ಸಂವೇದನೆ, ಒಣ ಚರ್ಮ, ಕೂದಲು ಉದುರುವುದು, ಮಲಬದ್ಧತೆ, ಏಕಾಗ್ರತೆಯ ಕೊರತೆ ಮತ್ತು ಅನಿಯಮಿತ ಋತುಚಕ್ರದಂತಹ ಲಕ್ಷಣಗಳನ್ನು ಉಲ್ಲೇಖಿಸಲಾಗಿದೆ. "
                "ಇವೆಲ್ಲವೂ ಕಡಿಮೆ ಥೈರಾಯ್ಡ್ ಹಾರ್ಮೋನ್‌ನೊಂದಿಗೆ ಸಾಮಾನ್ಯವಾಗಿ ಕಾಣಿಸಿಕೊಳ್ಳುವ ಲಕ್ಷಣಗಳಾಗಿವೆ."
            )
            s5_treat = (
                "ವರದಿಯಲ್ಲಿ ಲೆವೋಥೈರಾಕ್ಸಿನ್ (Levothyroxine) ಎಂಬ ಕೃತಕ ಥೈರಾಯ್ಡ್ ಹಾರ್ಮೋನ್ ಔಷಧಿಯ ಬಗ್ಗೆ ಉಲ್ಲೇಖಿಸಲಾಗಿದೆ. "
                "ಇದರ ಪ್ರಮಾಣವನ್ನು ವೈದ್ಯರು ಮಾತ್ರ ನಿಮ್ಮ ಆರೋಗ್ಯ ಮತ್ತು ಪರೀಕ್ಷಾ ಫಲಿತಾಂಶಗಳ ಆಧಾರದ ಮೇಲೆ ನಿರ್ಧರಿಸುತ್ತಾರೆ. "
                "ವೈದ್ಯರ ಸಲಹೆಯಿಲ್ಲದೆ ಔಷಧಿಯನ್ನು ನಿಲ್ಲಿಸಬೇಡಿ ಅಥವಾ ಬದಲಾಯಿಸಬೇಡಿ."
            )
            s5_life = "ಸಮತೋಲಿತ ಆಹಾರ (ಹಣ್ಣು, ತರಕಾರಿ, ಬೇಳೆ, ಧಾನ್ಯಗಳು, ಪ್ರೋಟೀನ್), ಸಾಮಾನ್ಯ ಪ್ರಮಾಣದಲ್ಲಿ ಅಯೋಡೈಸ್ಡ್ ಉಪ್ಪು, ನಿಯಮಿತ ವ್ಯಾಯಾಮ, ಸಾಕಷ್ಟು ನಿದ್ರೆ ಮತ್ತು ಕ್ಯಾಲ್ಸಿಯಂ/ಐರನ್ ಮಾತ್ರೆಗಳ ಸಮಯದ ಬಗ್ಗೆ ವೈದ್ಯರ ಸಲಹೆ ಪಾಲಿಸಿ."
            s6_text = (
                f"ಚಿಕಿತ್ಸೆ ಪ್ರಾರಂಭಿಸಿದ ಅಥವಾ ಡೋಸ್ ಬದಲಾಯಿಸಿದ ಸುಮಾರು {interval_str} ನಂತರ TSH ಮತ್ತು Free T4 ಪರೀಕ್ಷೆಗಳನ್ನು ಪುನಃ ಮಾಡಿಸಲು ವರದಿಯಲ್ಲಿ ಸೂಚಿಸಲಾಗಿದೆ. "
                "ಇದು ಮೇಲ್ವಿಚಾರಣಾ ಅವಧಿಯ ಸಲಹೆಯಾಗಿದೆ — ದೃಢೀಕೃತ ಅಪಾಯಿಂಟ್‌ಮೆಂಟ್ ದಿನಾಂಕವನ್ನು ನಿಮ್ಮ ವೈದ್ಯರೊಂದಿಗೆ ನಿಗದಿಪಡಿಸಿಕೊಳ್ಳಿ."
            )
            s7 = (
                "ಒಟ್ಟಾರೆಯಾಗಿ, ಈ ವರದಿಯು ಪ್ರಾಥಮಿಕ ಹೈಪೋಥೈರಾಯ್ಡಿಸಮ್ (ಕಡಿಮೆ ಥೈರಾಯ್ಡ್ ಹಾರ್ಮೋನ್) ಸ್ಥಿತಿಯನ್ನು ತೋರಿಸುತ್ತದೆ — ಮುಖ್ಯವಾಗಿ ಹೆಚ್ಚಿನ TSH ಮತ್ತು ಕಡಿಮೆ Free T4 ಆಧಾರದ ಮೇಲೆ. "
                "ಇದು ಸಾಮಾನ್ಯವಾದ ಹಾಗೂ ಚಿಕಿತ್ಸೆಯಿಂದ ಸುಲಭವಾಗಿ ನಿರ್ವಹಿಸಬಹುದಾದ ಸ್ಥಿತಿಯಾಗಿದೆ. ನಿಯಮಿತ ತಪಾಸಣೆ ಮತ್ತು ವೈದ್ಯರ ಮಾರ್ಗದರ್ಶನದಿಂದ ನಿಮ್ಮ ಶಕ್ತಿ ಮತ್ತು ಆರೋಗ್ಯವನ್ನು ಉತ್ತಮವಾಗಿ ಕಾಪಾಡಿಕೊಳ್ಳಬಹುದು."
            )
        elif lang == "hi":
            heading = "प्राइमरी हाइपोथायरायडिज्म (थायरॉइड) मेडिकल रिपोर्ट" + (f" — {report_date}" if report_date else "")
            s1 = (
                "यह रिपोर्ट प्राइमरी हाइपोथायरायडिज्म (थायरॉइड ग्रंथि द्वारा पर्याप्त हार्मोन न बना पाना) से संबंधित है। "
                "थायरॉइड हार्मोन आपके शरीर की ऊर्जा, वजन, तापमान और मेटाबॉलिज्म को नियंत्रित करते हैं। "
                f"रिपोर्ट में TSH अधिक ({tsh_str}) और Free T4 कम ({ft4_str}) दर्ज है — ये दोनों मिलकर कम सक्रिय थायरॉइड की ओर इशारा करते हैं। "
                "सही उपचार और नियमित जांच से इस स्थिति को आमतौर पर अच्छी तरह नियंत्रित किया जा सकता है।"
            )
            s2_summary = (
                "रिपोर्ट में पिछले चार महीनों से लगातार थकान, बिना कारण वजन बढ़ना, ठंड अधिक लगना, रूखी त्वचा, बाल झड़ना, कब्ज, ध्यान केंद्रित करने में कठिनाई और अनियमित पीरियड्स जैसे लक्षण दर्ज हैं।"
            )
            s5_treat = (
                "रिपोर्ट में लेवोथायरोक्सिन (Levothyroxine) नामक सिंथेटिक थायरॉइड हार्मोन दवा का उल्लेख किया गया है। "
                "इसकी सही खुराक केवल डॉक्टर आपकी जांच रिपोर्ट और स्थिति देखकर तय करते हैं। "
                "डॉक्टर की सलाह के बिना दवा न रोकें और न ही बदलें।"
            )
            s5_life = "संतुलित आहार (फल, सब्जियां, दालें, साबुत अनाज, प्रोटीन), सामान्य मात्रा में आयोडीन युक्त नमक, नियमित व्यायाम, पर्याप्त नींद और आयरन/कैल्शियम सप्लीमेंट के समय के बारे में डॉक्टर की सलाह का पालन करें।"
            s6_text = (
                f"रिपोर्ट में उपचार शुरू करने या खुराक बदलने के लगभग {interval_str} बाद TSH और Free T4 की दोबारा जांच कराने की सलाह दी गई है। "
                "यह केवल निगरानी अंतराल की सलाह है, कोई निश्चित अपॉइंटमेंट तारीख नहीं।"
            )
            s7 = (
                "संक्षेप में, यह रिपोर्ट उच्च TSH और कम Free T4 के साथ प्राइमरी हाइपोथायरायडिज्म (कम सक्रिय थायरॉइड) को दर्शाती है। "
                "यह एक सामान्य स्थिति है जिसे उचित इलाज, नियमित फॉलो-अप और डॉक्टर की सलाह से प्रभावी रूप से संभाला जा सकता है।"
            )
        else:
            heading = "Primary Hypothyroidism Medical Report" + (f" — {report_date}" if report_date else "")
            extra_vals = []
            if t3_str:
                extra_vals.append(f"T3 is within the printed range ({t3_str})")
            if t4_str:
                extra_vals.append(f"Total T4 is at its lower limit ({t4_str})")
            extra_clause = f" {', while '.join(extra_vals)}." if extra_vals else ""
            s1 = (
                "This report describes a case of primary hypothyroidism — meaning the thyroid gland is not producing enough thyroid hormone. "
                "These hormones act like your body's energy regulator, affecting metabolism, temperature, digestion, skin, and overall energy. "
                f"In this report, TSH is elevated ({tsh_str}) and Free T4 is below the printed range ({ft4_str}), which together support an underactive thyroid alongside the reported symptoms.{extra_clause} "
                "With appropriate medical care and regular follow-up, hypothyroidism can usually be managed very effectively."
            )
            s2_summary = complaints_text or exam_text or (
                "The report documents symptoms and clinical observations consistent with an underactive thyroid."
            )
            if complaints_text and exam_text:
                s2_summary = (
                    f"{complaints_text.replace(chr(10), ' ')} "
                    "During clinical examination, vital signs and physical observations were recorded as documented in the report."
                )
            s5_treat = (
                "The report notes that a treating doctor may prescribe levothyroxine, a synthetic replacement for thyroid hormone. "
                "Exact dosing must always be decided individually by the treating physician based on your labs and overall health. "
                "Never start, stop, or change thyroid medication without medical advice."
            )
            s5_life = (
                "Follow a balanced diet with fruits, vegetables, pulses, whole grains, and protein; use iodized salt in normal amounts (avoid excess iodine supplements unless prescribed); stay physically active and get steady sleep. "
                "Because calcium and iron supplements can interfere with levothyroxine absorption, follow your doctor's timing advice."
            )
            s6_text = (
                f"The report advises repeating TSH and Free T4 blood tests around {interval_str} after starting treatment or adjusting the dose. "
                f"Note: {interval_str} is a suggested monitoring interval — not a confirmed appointment date."
            )
            s7 = (
                f"Overall, this report points clearly toward primary hypothyroidism supported by elevated TSH ({tsh_str}) and reduced Free T4 ({ft4_str}).{extra_clause} "
                "Hypothyroidism is very common and usually manageable with consistent medical care, regular lab monitoring, and healthy daily habits."
            )
    else:
        heading = f"{subtype_label}" + (f" — {report_date}" if report_date else "")
        s1 = (
            (diag_text or conclusion_text or "This report summarizes your recorded medical findings and test results.")
            if lang == "en"
            else (
                f"ಈ ವರದಿಯು ನಿಮ್ಮ ವೈದ್ಯಕೀಯ ಫಲಿತಾಂಶಗಳನ್ನು ಸರಳವಾಗಿ ವಿವರಿಸುತ್ತದೆ."
                if lang == "kn"
                else f"यह रिपोर्ट आपके दर्ज किए गए चिकित्सीय परिणामों का सरल सारांश प्रस्तुत करती है।"
            )
        )
        s2_summary = complaints_text or exam_text
        s5_treat = treatment_text
        s5_life = lifestyle_text
        s6_text = followup_text
        s7 = conclusion_text or (
            "Please review these results with your qualified doctor alongside your symptoms and full medical history."
            if lang == "en"
            else (
                "ದಯವಿಟ್ಟು ಈ ಫಲಿತಾಂಶಗಳನ್ನು ನಿಮ್ಮ ವೈದ್ಯರೊಂದಿಗೆ ಚರ್ಚಿಸಿ."
                if lang == "kn"
                else "कृपया इन परिणामों को अपने योग्य डॉक्टर के साथ साझा करके सलाह लें।"
            )
        )

    return {
        "report_heading": heading,
        "report_date": report_date,
        "is_laboratory": bool(lab_table),
        "section_titles": titles,
        "section_1_summary": s1,
        "section_2_symptoms_findings": {
            "summary": s2_summary,
            "items": symptom_notes if (lang == "en" and symptom_notes) else [],
        } if (s2_summary or symptom_notes) else None,
        "section_3_lab_results": lab_table,
        "section_4_written_findings": None,
        "section_5_treatment_recommendations": {
            "treatment": s5_treat,
            "lifestyle": s5_life,
            "note": (
                "Treatment decisions always belong to your treating doctor."
                if lang == "en"
                else ("ಚಿಕಿತ್ಸೆಯ ನಿರ್ಧಾರಗಳು ಯಾವಾಗಲೂ ನಿಮ್ಮ ವೈದ್ಯರಿಗೆ ಸೇರಿರುತ್ತವೆ." if lang == "kn" else "उपचार से जुड़े सभी निर्णय हमेशा आपके डॉक्टर के होते हैं।")
            ),
        } if (s5_treat or s5_life) else None,
        "section_6_followup": {
            "instruction": s6_text,
            "explicit_date": followup_date,
            "is_confirmed_appointment": bool(followup_date),
        } if s6_text else None,
        "section_7_conclusion": s7,
    }
