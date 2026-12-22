import re
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Optional

from app.ai.data_validation import normalize_parameter_name
from app.ai.longitudinal_engine import (
    ParameterLongitudinalSummary,
    evaluate_reference_range,
    normalize_unit_for_parameter,
)
from app.ai.medical_knowledge_base import (
    get_kb_disclaimer,
    get_kb_parameter,
    get_knowledge_base_metadata,
)
from app.core.config import get_settings
from app.services.translation_service import TranslationProvider, translate_dynamic_snippet

EXPLANATION_ENGINE_VERSION = "exp-v2.0.0"

# Localized curated structural phrase templates for English (en), Kannada (kn), and Hindi (hi).
_TEMPLATES: dict[str, dict[str, str]] = {
    "en": {
        "recorded_value_with_date": "Recorded value: {val} {unit} (test date: {date_str}).",
        "recorded_value_no_date": "Recorded value: {val} {unit} (test date not printed).",
        "ref_range_printed": "Printed laboratory reference range: {ref_range} {unit}.",
        "ref_range_missing": "Printed laboratory reference range: Not available on extracted report.",
        "status_within": "Within the printed reference range ({ref_range} {unit}).",
        "status_below": "Below the printed reference range ({ref_range} {unit}).",
        "status_above": "Above the printed reference range ({ref_range} {unit}).",
        "status_unknown_range": "Comparison unavailable because the printed reference range was not extracted.",
        "status_uncertain": "This result could not be read clearly from the uploaded report. Please check the original document or upload a clearer copy.",
        "uncertain_what": "This test entry could not be read clearly from the uploaded document.",
        "uncertain_meaning": "Please compare this entry with your original printed report before relying on it.",
        "uncertain_significance": "Because the number or unit could not be read clearly, no medical interpretation is shown for this item.",
        "uncertain_single_note": "Verify this value against your original report or upload a clearer copy.",
        "uncertain_consult": "Check this value against your original report and share it with your doctor.",
        "history_delta": "Historical comparison (confirmed records): previous value was {prev} {unit} ({prev_date}), latest confirmed value is {latest} {unit} ({latest_date}) — {dir_word} by {pct}%.",
        "history_single": "Historical comparison: Only this confirmed reading is recorded so far for {name}.",
        "dir_increased": "increased",
        "dir_decreased": "decreased",
        "dir_unchanged": "unchanged",
        "overview_header": (
            "Educational summary for your medical report ({date_str})."
        ),
        "overview_no_measurements": (
            "This summary is based on the readable text of your uploaded medical report."
        ),
        "overview_verification_note": "",
        "outside_summary_item": "{loc_name} ({en_name}): {val} {unit} — {status_label} (printed range: {ref_range}).",
        "no_outside_detected": "None of the confirmed measurements with printed ranges fell outside the laboratory's printed limits. Note: A normal lab value alone does not rule out all health concerns or certify complete health.",
        "uncertain_summary_note": "{count} measurement(s) have low OCR confidence or remain unconfirmed and were excluded from clinical interpretation until verified.",
        "next_step_confirm": "Review and confirm all OCR-extracted numbers against your original paper report before drawing conclusions.",
        "next_step_track": "Continue storing future confirmed lab reports to observe verified longitudinal patterns.",
        "next_step_verify": "Keep your original laboratory copy alongside the verification evidence (status: {ver_status}).",
        "doctor_guidance_standard": "Bring this report and any previous reports to a qualified doctor who can interpret every result alongside your symptoms, age, and medical history. Never start, stop, or adjust medicines without medical supervision.",
        "urgent_guidance": "IMPORTANT NOTICE: One or more confirmed readings ({params}) are substantially outside typical laboratory alert limits. Do not ignore these findings — contact a qualified doctor promptly or seek urgent medical attention, especially if you feel unwell.",
        "unit_not_printed": "(unit not specified)",
        "date_not_printed": "date not printed",
    },
    "kn": {
        "recorded_value_with_date": "ದಾಖಲಾದ ಮೌಲ್ಯ: {val} {unit} (ಪರೀಕ್ಷಾ ದಿನಾಂಕ: {date_str}).",
        "recorded_value_no_date": "ದಾಖಲಾದ ಮೌಲ್ಯ: {val} {unit} (ಪರೀಕ್ಷಾ ದಿನಾಂಕ ಮುದ್ರಿತವಾಗಿಲ್ಲ).",
        "ref_range_printed": "ಪ್ರಯೋಗಾಲಯದ ಮುದ್ರಿತ ಉಲ್ಲೇಖ ಮಿತಿ (Reference Range): {ref_range} {unit}.",
        "ref_range_missing": "ಪ್ರಯೋಗಾಲಯದ ಮುದ್ರಿತ ಉಲ್ಲೇಖ ಮಿತಿ: ಈ ವರದಿಯಲ್ಲಿ ಲಭ್ಯವಾಗಿಲ್ಲ.",
        "status_within": "ಮುದ್ರಿತ ಉಲ್ಲೇಖ ಮಿತಿಯ ಒಳಗಿದೆ ({ref_range} {unit}).",
        "status_below": "ಮುದ್ರಿತ ಉಲ್ಲೇಖ ಮಿತಿಗಿಂತ ಕಡಿಮೆಯಿದೆ ({ref_range} {unit}).",
        "status_above": "ಮುದ್ರಿತ ಉಲ್ಲೇಖ ಮಿತಿಗಿಂತ ಹೆಚ್ಚಾಗಿದೆ ({ref_range} {unit}).",
        "status_unknown_range": "ಮುದ್ರಿತ ಉಲ್ಲೇಖ ಮಿತಿ ಲಭ್ಯವಿಲ್ಲದ ಕಾರಣ ಮಿತಿ ಹೋಲಿಕೆ ಸಾಧ್ಯವಾಗಿಲ್ಲ.",
        "status_uncertain": "ಅಪ್‌ಲೋಡ್ ಮಾಡಿದ ವರದಿಯಿಂದ ಈ ಫಲಿತಾಂಶವನ್ನು ಸ್ಪಷ್ಟವಾಗಿ ಓದಲು ಸಾಧ್ಯವಾಗಲಿಲ್ಲ. ದಯವಿಟ್ಟು ಮೂಲ ವರದಿಯನ್ನು ಪರಿಶೀಲಿಸಿ ಅಥವಾ ಸ್ಪಷ್ಟವಾದ ಪ್ರತಿಯನ್ನು ಅಪ್‌ಲೋಡ್ ಮಾಡಿ.",
        "uncertain_what": "ಈ ಪರೀಕ್ಷಾ ನಮೂದನ್ನು ವರದಿಯಿಂದ ಸ್ಪಷ್ಟವಾಗಿ ಓದಲು ಸಾಧ್ಯವಾಗಲಿಲ್ಲ.",
        "uncertain_meaning": "ಈ ಮೌಲ್ಯವನ್ನು ಅವಲಂಬಿಸುವ ಮೊದಲು ದಯವಿಟ್ಟು ನಿಮ್ಮ ಮೂಲ ಮುದ್ರಿತ ವರದಿಯೊಂದಿಗೆ ಹೋಲಿಸಿ ಪರಿಶೀಲಿಸಿ.",
        "uncertain_significance": "ಸಂಖ್ಯೆ ಅಥವಾ ಘಟಕವನ್ನು ಸ್ಪಷ್ಟವಾಗಿ ಓದಲು ಸಾಧ್ಯವಾಗದ ಕಾರಣ, ಈ ಅಂಶಕ್ಕೆ ವೈದ್ಯಕೀಯ ವಿವರಣೆಯನ್ನು ತೋರಿಸಲಾಗಿಲ್ಲ.",
        "uncertain_single_note": "ನಿಮ್ಮ ಮೂಲ ವರದಿಯೊಂದಿಗೆ ಈ ಮೌಲ್ಯವನ್ನು ಪರಿಶೀಲಿಸಿ ಅಥವಾ ಸ್ಪಷ್ಟವಾದ ಪ್ರತಿಯನ್ನು ಅಪ್‌ಲೋಡ್ ಮಾಡಿ.",
        "uncertain_consult": "ಈ ಮೌಲ್ಯವನ್ನು ನಿಮ್ಮ ಮೂಲ ವರದಿಯೊಂದಿಗೆ ಪರಿಶೀಲಿಸಿ ಮತ್ತು ನಿಮ್ಮ ವೈದ್ಯರೊಂದಿಗೆ ಹಂಚಿಕೊಳ್ಳಿ.",
        "history_delta": "ಹಿಂದಿನ ವರದಿಗಳ ಹೋಲಿಕೆ (ದೃಢೀಕೃತ): ಹಿಂದಿನ ಮೌಲ್ಯ {prev} {unit} ({prev_date}), ಇತ್ತೀಚಿನ ದೃಢೀಕೃತ ಮೌಲ್ಯ {latest} {unit} ({latest_date}) — {pct}% {dir_word}.",
        "history_single": "ಹಿಂದಿನ ವರದಿಗಳ ಹೋಲಿಕೆ: {name} ಪರೀಕ್ಷೆಗೆ ಇದುವರೆಗೆ ಈ ಒಂದು ದೃಢೀಕೃತ ಮೌಲ್ಯ ಮಾತ್ರ ದಾಖಲಾಗಿದೆ.",
        "dir_increased": "ಹೆಚ್ಚಾಗಿದೆ",
        "dir_decreased": "ಕಡಿಮೆಯಾಗಿದೆ",
        "dir_unchanged": "ಬದಲಾವಣೆ ಇಲ್ಲ",
        "overview_header": (
            "ನಿಮ್ಮ ವೈದ್ಯಕೀಯ ವರದಿಯ ಶೈಕ್ಷಣಿಕ ಸಾರಾಂಶ ({date_str})."
        ),
        "overview_no_measurements": (
            "ಅಪ್‌ಲೋಡ್ ಮಾಡಿದ ವರದಿಯ ಓದಬಲ್ಲ ಪಠ್ಯದ ಆಧಾರದ ಮೇಲೆ ಈ ಸಾರಾಂಶವನ್ನು ಸಿದ್ಧಪಡಿಸಲಾಗಿದೆ."
        ),
        "overview_verification_note": "",
        "outside_summary_item": "{loc_name} ({en_name}): {val} {unit} — {status_label} (ಮುದ್ರಿತ ಮಿತಿ: {ref_range}).",
        "no_outside_detected": "ಮುದ್ರಿತ ಮಿತಿಯನ್ನು ಹೊಂದಿರುವ ದೃಢೀಕೃತ ಪರೀಕ್ಷೆಗಳಲ್ಲಿ ಯಾವುದೂ ಪ್ರಯೋಗಾಲಯದ ಮಿತಿಯಿಂದ ಹೊರಗಿಲ್ಲ. ಗಮನಿಸಿ: ಸಾಮಾನ್ಯ ವರದಿಯೊಂದೇ ಸಂಪೂರ್ಣ ಆರೋಗ್ಯವನ್ನು ಖಚಿತಪಡಿಸುವುದಿಲ್ಲ.",
        "uncertain_summary_note": "{count} ಪರೀಕ್ಷಾ ಮೌಲ್ಯಗಳು ಕಡಿಮೆ OCR ವಿಶ್ವಾಸಾರ್ಹತೆಯನ್ನು ಹೊಂದಿವೆ ಅಥವಾ ದೃಢೀಕರಿಸಲಾಗಿಲ್ಲ; ಅವುಗಳನ್ನು ಪರಿಶೀಲಿಸುವವರೆಗೆ ವ್ಯಾಖ್ಯಾನದಿಂದ ಹೊರಗಿಡಲಾಗಿದೆ.",
        "next_step_confirm": "ಯಾವುದೇ ತೀರ್ಮಾನಕ್ಕೆ ಬರುವ ಮೊದಲು OCR ಮೂಲಕ ಪಡೆದ ಎಲ್ಲಾ ಸಂಖ್ಯೆಗಳನ್ನು ಮೂಲ ಕಾಗದದ ವರದಿಯೊಂದಿಗೆ ದೃಢೀಕರಿಸಿ.",
        "next_step_track": "ದೃಢೀಕೃತ ಆರೋಗ್ಯ ಬದಲಾವಣೆಗಳನ್ನು ಗಮನಿಸಲು ಭವಿಷ್ಯದ ವರದಿಗಳನ್ನು ಸುರಕ್ಷಿತವಾಗಿ ಸಂಗ್ರಹಿಸಿ.",
        "next_step_verify": "ಪರಿಶೀಲನಾ ಮಾಹಿತಿಯೊಂದಿಗೆ (ಸ್ಥಿತಿ: {ver_status}) ನಿಮ್ಮ ಮೂಲ ಪ್ರಯೋಗಾಲಯ ವರದಿಯನ್ನು ಜೋಪಾನವಾಗಿ ಇರಿಸಿ.",
        "doctor_guidance_standard": "ನಿಮ್ಮ ಲಕ್ಷಣಗಳು, ವಯಸ್ಸು ಮತ್ತು ವೈದ್ಯಕೀಯ ಇತಿಹಾಸದೊಂದಿಗೆ ಈ ವರದಿ ಮತ್ತು ಹಿಂದಿನ ವರದಿಗಳನ್ನು ಅರ್ಥೈಸಲು ಅರ್ಹ ವೈದ್ಯರನ್ನು ಭೇಟಿಯಾಗಿ. ವೈದ್ಯರ ಸಲಹೆಯಿಲ್ಲದೆ ಯಾವುದೇ ಔಷಧಿಯನ್ನು ಪ್ರಾರಂಭಿಸಬೇಡಿ ಅಥವಾ ನಿಲ್ಲಿಸಬೇಡಿ.",
        "urgent_guidance": "ಮುಖ್ಯ ಸೂಚನೆ: ದೃಢೀಕೃತ ಪರೀಕ್ಷಾ ಮೌಲ್ಯಗಳಲ್ಲಿ ({params}) ಗಮನಾರ್ಹ ವ್ಯತ್ಯಾಸ ಕಂಡುಬಂದಿದೆ. ದಯವಿಟ್ಟು ತಡಮಾಡದೆ ಅರ್ಹ ವೈದ್ಯರನ್ನು ಸಂಪರ್ಕಿಸಿ ಅಥವಾ ಅನಾರೋಗ್ಯ ಅನಿಸಿದರೆ ತುರ್ತು ವೈದ್ಯಕೀಯ ಸಹಾಯ ಪಡೆಯಿರಿ.",
        "unit_not_printed": "(ಘಟಕ ನಮೂದಿಸಿಲ್ಲ)",
        "date_not_printed": "ದಿನಾಂಕ ಮುದ್ರಿತವಾಗಿಲ್ಲ",
    },
    "hi": {
        "recorded_value_with_date": "दर्ज किया गया मान: {val} {unit} (जांच दिनांक: {date_str}).",
        "recorded_value_no_date": "दर्ज किया गया मान: {val} {unit} (जांच दिनांक छपा नहीं है).",
        "ref_range_printed": "प्रयोगशाला की छपी संदर्भ सीमा (Reference Range): {ref_range} {unit}.",
        "ref_range_missing": "प्रयोगशाला की छपी संदर्भ सीमा: इस रिपोर्ट में उपलब्ध नहीं है।",
        "status_within": "छपी हुई संदर्भ सीमा के भीतर ({ref_range} {unit})।",
        "status_below": "छपी हुई संदर्भ सीमा से कम ({ref_range} {unit})।",
        "status_above": "छपी हुई संदर्भ सीमा से अधिक ({ref_range} {unit})।",
        "status_unknown_range": "छपी हुई संदर्भ सीमा उपलब्ध न होने के कारण तुलना नहीं की जा सकी।",
        "status_uncertain": "अपलोड की गई रिपोर्ट से यह परिणाम स्पष्ट रूप से पढ़ा नहीं जा सका। कृपया मूल दस्तावेज़ जांचें या स्पष्ट प्रति अपलोड करें।",
        "uncertain_what": "यह जांच प्रविष्टि रिपोर्ट से स्पष्ट रूप से पढ़ी नहीं जा सकी।",
        "uncertain_meaning": "इस पर निर्भर होने से पहले कृपया अपनी मूल प्रिंटेड रिपोर्ट से मिलान करें।",
        "uncertain_significance": "संख्या या इकाई स्पष्ट न होने के कारण इस परिणाम की चिकित्सीय व्याख्या नहीं दिखाई गई है।",
        "uncertain_single_note": "अपनी मूल रिपोर्ट से इस मान की जांच करें या स्पष्ट प्रति अपलोड करें।",
        "uncertain_consult": "कृपया अपनी मूल रिपोर्ट से मिलान करें और डॉक्टर से साझा करें।",
        "history_delta": "पिछली रिपोर्ट से तुलना (पुष्ट रिकॉर्ड): पिछला मान {prev} {unit} ({prev_date}), नवीनतम पुष्ट मान {latest} {unit} ({latest_date}) — {pct}% {dir_word}।",
        "history_single": "पिछली रिपोर्ट से तुलना: {name} के लिए अभी तक केवल यही एक पुष्ट मान दर्ज है।",
        "dir_increased": "बढ़ा है",
        "dir_decreased": "कम हुआ है",
        "dir_unchanged": "समान रहा",
        "overview_header": (
            "आपकी मेडिकल रिपोर्ट का शैक्षिक सारांश ({date_str})।"
        ),
        "overview_no_measurements": (
            "यह सारांश आपकी अपलोड की गई रिपोर्ट के पठनीय पाठ पर आधारित है।"
        ),
        "overview_verification_note": "",
        "outside_summary_item": "{loc_name} ({en_name}): {val} {unit} — {status_label} (छपी सीमा: {ref_range})।",
        "no_outside_detected": "जिन पुष्ट परीक्षणों की संदर्भ सीमा छपी थी, उनमें से कोई भी मान लैब की सीमा से बाहर नहीं था। ध्यान दें: केवल सामान्य लैब मान किसी व्यक्ति के पूरी तरह स्वस्थ होने की गारंटी नहीं देते।",
        "uncertain_summary_note": "{count} परीक्षण मानों की OCR विश्वसनीयता कम है या उनकी पुष्टि नहीं हुई है, इसलिए सत्यापन तक उन्हें व्याख्या से बाहर रखा गया है।",
        "next_step_confirm": "किसी भी निष्कर्ष पर पहुंचने से पहले OCR द्वारा निकाली गई सभी संख्याओं का अपनी मूल पेपर रिपोर्ट से मिलान कर पुष्टि करें।",
        "next_step_track": "सत्यापित स्वास्थ्य रुझान देखने के लिए भविष्य की पुष्ट लैब रिपोर्ट्स सुरक्षित रखें।",
        "next_step_verify": "दस्तावेज़ सत्यापन विवरण (स्थिति: {ver_status}) के साथ अपनी मूल प्रयोगशाला प्रति संभालकर रखें।",
        "doctor_guidance_standard": "इस रिपोर्ट और पिछली रिपोर्ट्स को योग्य डॉक्टर को दिखाएं, जो आपके लक्षणों, उम्र और स्वास्थ्य इतिहास के साथ सही व्याख्या कर सकें। डॉक्टर की सलाह के बिना कोई भी दवा शुरू, बंद या बदलें नहीं।",
        "urgent_guidance": "महत्वपूर्ण सूचना: एक या अधिक पुष्ट मान ({params}) सामान्य सतर्कता सीमा से काफी बाहर हैं। इन परिणामों को नजरअंदाज न करें — शीघ्र योग्य डॉक्टर से संपर्क करें या अस्वस्थ महसूस होने पर तुरंत चिकित्सीय सहायता लें।",
        "unit_not_printed": "(यूनिट नहीं लिखी गई)",
        "date_not_printed": "दिनांक नहीं छपा है",
    },
}

# Safety patterns blocking unauthorized diagnostic claims, prescriptions, dosages, or false normality assurances.
_UNSAFE_PROHIBITED_PATTERNS = (
    re.compile(r"\byou (?:definitely )?have\b", re.IGNORECASE),
    re.compile(r"\bdiagnosed with\b", re.IGNORECASE),
    re.compile(r"\btake\s+\d+\s*(?:mg|mcg|ml|tablet|tablets|pill|pills)\b", re.IGNORECASE),
    re.compile(r"\byou are completely healthy\b", re.IGNORECASE),
    re.compile(r"\byour report is 100% normal\b", re.IGNORECASE),
)


@dataclass(frozen=True)
class ExplanationMeasurementInput:
    measurement_id: uuid.UUID
    test_name: str
    numerical_value: Optional[float]
    original_value_text: str
    unit: Optional[str]
    reference_min: Optional[float]
    reference_max: Optional[float]
    reference_range_text: Optional[str]
    measured_at: Optional[datetime]
    extraction_confidence: Optional[float]
    needs_manual_confirmation: bool
    patient_confirmed: bool


@dataclass
class ParameterExplanationData:
    measurement_id: uuid.UUID
    standard_name: str
    english_name: str
    localized_name: str
    recorded_value_text: str
    recorded_unit: Optional[str]
    printed_reference_range: Optional[str]
    test_date: Optional[str]
    range_status: str
    is_uncertain_ocr: bool
    patient_confirmed: bool
    what_it_measures: str
    parameter_meaning: str
    recorded_value_explanation: str
    reference_range_explanation: str
    range_status_explanation: str
    general_significance: str
    single_abnormal_precaution: str
    consultation_guidance: str
    historical_context: Optional[str]
    translation_fallback_used: bool = False


@dataclass
class GeneratedReportExplanation:
    report_id: uuid.UUID
    patient_id: uuid.UUID
    language: str
    explanation_version: str
    knowledge_base_version: str
    source_measurement_ids: list[uuid.UUID]
    disclaimer: str
    overall_overview: str
    important_measurements: list[str] = field(default_factory=list)
    outside_reference_items: list[str] = field(default_factory=list)
    terminology_explanations: list[ParameterExplanationData] = field(default_factory=list)
    possible_general_significance: list[str] = field(default_factory=list)
    historical_changes_summary: list[str] = field(default_factory=list)
    suggested_next_steps: list[str] = field(default_factory=list)
    doctor_consultation_guidance: str = ""
    urgent_care_notice: Optional[str] = None
    translation_provider_used: str = "curated_local"
    translation_fallback_used: bool = False
    safety_check_passed: bool = True


def _is_measurement_uncertain(item: ExplanationMeasurementInput, low_conf_threshold: float) -> bool:
    """
    Part 8 safety rule: unconfirmed items that also have low OCR confidence or manual flag
    must NEVER be interpreted as confirmed findings.
    """
    if item.patient_confirmed:
        return False
    if item.needs_manual_confirmation:
        return True
    if item.extraction_confidence is not None and item.extraction_confidence < low_conf_threshold:
        return True
    return False


def enforce_medical_safety_guard(texts: list[str]) -> bool:
    """Verify generated educational strings contain zero diagnostic or dosage/prescription claims."""
    for t in texts:
        for pat in _UNSAFE_PROHIBITED_PATTERNS:
            if pat.search(t):
                raise ValueError(f"Medical safety guard rejected prohibited wording matching {pat.pattern}.")
    return True


def _format_ref_range_display(item: ExplanationMeasurementInput) -> Optional[str]:
    if item.reference_range_text and item.reference_range_text.strip():
        return item.reference_range_text.strip()
    if item.reference_min is not None and item.reference_max is not None:
        return f"{item.reference_min:g} - {item.reference_max:g}"
    if item.reference_min is not None:
        return f">= {item.reference_min:g}"
    if item.reference_max is not None:
        return f"<= {item.reference_max:g}"
    return None


def generate_multilingual_report_explanation(
    *,
    report_id: uuid.UUID,
    patient_id: uuid.UUID,
    report_filename: str,
    report_uploaded_at: datetime,
    verification_status: str,
    measurements: list[ExplanationMeasurementInput],
    longitudinal_by_param: dict[str, ParameterLongitudinalSummary],
    language: str,
    allow_external_translation: bool = False,
    translation_provider_override: Optional[TranslationProvider] = None,
) -> GeneratedReportExplanation:
    """
    Generate structured, patient-friendly multilingual report explanation in English (en),
    Kannada (kn), or Hindi (hi) while preserving exact numeric values, units, dates,
    and lab reference ranges.
    """
    kb_meta = get_knowledge_base_metadata()
    tpl = _TEMPLATES[language]
    low_conf_threshold = get_settings().OCR_LOW_CONFIDENCE_THRESHOLD

    disclaimer = get_kb_disclaimer(language)
    any_fallback = False
    provider_used = "curated_local"

    param_explanations: list[ParameterExplanationData] = []
    important_items: list[str] = []
    outside_items: list[str] = []
    significance_summary: list[str] = []
    historical_lines: list[str] = []
    critical_alert_names: list[str] = []

    confirmed_count = 0
    outside_count = 0
    uncertain_count = 0

    for item in measurements:
        canon_name = normalize_parameter_name(item.test_name) or item.test_name.strip()
        kb_entry = get_kb_parameter(canon_name)
        is_uncertain = _is_measurement_uncertain(item, low_conf_threshold)

        val_text = (
            f"{item.numerical_value:g}" if item.numerical_value is not None else item.original_value_text
        )
        unit_display = item.unit.strip() if item.unit and item.unit.strip() else tpl["unit_not_printed"]
        date_str = item.measured_at.strftime("%Y-%m-%d") if item.measured_at else None
        ref_range_display = _format_ref_range_display(item)

        if is_uncertain:
            uncertain_count += 1
            conf_str = f"{item.extraction_confidence:.1f}" if item.extraction_confidence is not None else "N/A"
            range_status = "uncertain_pending_confirmation"
            loc_name = (
                kb_entry["translations"][language]["localized_name"]
                if kb_entry and language in kb_entry["translations"]
                else f"{item.test_name}"
            )
            p_exp = ParameterExplanationData(
                measurement_id=item.measurement_id,
                standard_name=canon_name,
                english_name=canon_name,
                localized_name=loc_name,
                recorded_value_text=val_text,
                recorded_unit=item.unit,
                printed_reference_range=ref_range_display,
                test_date=date_str,
                range_status=range_status,
                is_uncertain_ocr=True,
                patient_confirmed=item.patient_confirmed,
                what_it_measures=tpl["uncertain_what"].format(raw_name=item.test_name),
                parameter_meaning=tpl["uncertain_meaning"],
                recorded_value_explanation=(
                    tpl["recorded_value_with_date"].format(val=val_text, unit=unit_display, date_str=date_str)
                    if date_str
                    else tpl["recorded_value_no_date"].format(val=val_text, unit=unit_display)
                ),
                reference_range_explanation=(
                    tpl["ref_range_printed"].format(ref_range=ref_range_display, unit=unit_display)
                    if ref_range_display
                    else tpl["ref_range_missing"]
                ),
                range_status_explanation=tpl["status_uncertain"].format(conf=conf_str),
                general_significance=tpl["uncertain_significance"],
                single_abnormal_precaution=tpl["uncertain_single_note"],
                consultation_guidance=tpl["uncertain_consult"],
                historical_context=None,
                translation_fallback_used=False,
            )
            param_explanations.append(p_exp)
            important_items.append(f"{loc_name}: {val_text} {unit_display} ({tpl['status_uncertain'].format(conf=conf_str)})")
            continue

        confirmed_count += 1
        range_status, outside_flag = evaluate_reference_range(
            item.numerical_value, item.reference_min, item.reference_max
        )
        if outside_flag is True:
            outside_count += 1

        if range_status == "within_reference_range":
            interp_key = "within"
            status_expl = tpl["status_within"].format(ref_range=ref_range_display or "", unit=unit_display)
        elif range_status == "below_reference_range":
            interp_key = "below"
            status_expl = tpl["status_below"].format(ref_range=ref_range_display or "", unit=unit_display)
        elif range_status == "above_reference_range":
            interp_key = "above"
            status_expl = tpl["status_above"].format(ref_range=ref_range_display or "", unit=unit_display)
        else:
            interp_key = "unknown_range"
            status_expl = tpl["status_unknown_range"]

        # Retrieve curated multilingual KB entry or use modular translation service fallback
        param_fallback = False
        if kb_entry and language in kb_entry.get("translations", {}):
            tr = kb_entry["translations"][language]
            loc_name = tr["localized_name"]
            what_measures = tr["what_it_measures"]
            meaning = tr["meaning"]
            gen_sig = tr["general_interpretation"][interp_key]
            single_note = tr["single_abnormal_note"]
            consult_guide = tr["precautions_and_consultation"]

            # Critical medical threshold safety alert (strictly on confirmed values!)
            if item.patient_confirmed and item.numerical_value is not None:
                c_low = kb_entry.get("critical_low")
                c_high = kb_entry.get("critical_high")
                # Normalize compatible units (e.g. mmol/L Glucose -> mg/dL) for critical threshold comparison
                _, norm_val, _, _, _ = normalize_unit_for_parameter(
                    canon_name, item.unit, item.numerical_value, item.reference_min, item.reference_max
                )
                chk_val = norm_val if norm_val is not None else item.numerical_value
                if (c_low is not None and chk_val <= float(c_low)) or (
                    c_high is not None and chk_val >= float(c_high)
                ):
                    critical_alert_names.append(f"{loc_name}: {val_text} {unit_display}")
        else:
            # Parameter not in curated KB -> route dynamic text cleanly through modular TranslationService
            dyn_what = translate_dynamic_snippet(
                f"{canon_name} is a laboratory test recorded on your medical report.",
                target_language=language,
                allow_external_translation=allow_external_translation,
                provider_override=translation_provider_override,
            )
            dyn_sig = translate_dynamic_snippet(
                "Please ask your healthcare provider how this parameter relates to your printed reference range.",
                target_language=language,
                allow_external_translation=allow_external_translation,
                provider_override=translation_provider_override,
            )
            param_fallback = dyn_what.fallback_used or dyn_sig.fallback_used
            if param_fallback:
                any_fallback = True
                provider_used = dyn_what.provider_used
            elif dyn_what.provider_used != "curated_local":
                provider_used = dyn_what.provider_used

            loc_name = canon_name
            what_measures = dyn_what.text
            meaning = dyn_sig.text
            gen_sig = status_expl
            single_note = (
                "A single laboratory reading outside the printed limits does not establish a medical diagnosis."
                if language == "en"
                else dyn_sig.text
            )
            consult_guide = tpl["doctor_guidance_standard"]

        # Historical context from confirmed longitudinal data if available
        hist_context: Optional[str] = None
        long_sum = longitudinal_by_param.get(canon_name)
        if long_sum is not None:
            if (
                long_sum.comparable_readings_count >= 2
                and long_sum.previous_value is not None
                and long_sum.latest_confirmed_value is not None
            ):
                dir_key = f"dir_{long_sum.direction}" if f"dir_{long_sum.direction}" in tpl else "dir_unchanged"
                pct_val = f"{abs(long_sum.percentage_change):.1f}" if long_sum.percentage_change is not None else "0.0"
                hist_context = tpl["history_delta"].format(
                    prev=f"{long_sum.previous_value:g}",
                    unit=long_sum.latest_unit or "",
                    prev_date=long_sum.previous_date.strftime("%Y-%m-%d") if long_sum.previous_date else "",
                    latest=f"{long_sum.latest_confirmed_value:g}",
                    latest_date=long_sum.latest_date.strftime("%Y-%m-%d") if long_sum.latest_date else "",
                    pct=pct_val,
                    dir_word=tpl[dir_key],
                )
                if hist_context not in historical_lines:
                    historical_lines.append(hist_context)
            elif long_sum.confirmed_readings_count == 1:
                hist_context = tpl["history_single"].format(name=loc_name)

        rec_expl = (
            tpl["recorded_value_with_date"].format(val=val_text, unit=unit_display, date_str=date_str)
            if date_str
            else tpl["recorded_value_no_date"].format(val=val_text, unit=unit_display)
        )
        ref_expl = (
            tpl["ref_range_printed"].format(ref_range=ref_range_display, unit=unit_display)
            if ref_range_display
            else tpl["ref_range_missing"]
        )

        p_exp = ParameterExplanationData(
            measurement_id=item.measurement_id,
            standard_name=canon_name,
            english_name=canon_name,
            localized_name=loc_name,
            recorded_value_text=val_text,
            recorded_unit=item.unit,
            printed_reference_range=ref_range_display,
            test_date=date_str,
            range_status=range_status,
            is_uncertain_ocr=False,
            patient_confirmed=item.patient_confirmed,
            what_it_measures=what_measures,
            parameter_meaning=meaning,
            recorded_value_explanation=rec_expl,
            reference_range_explanation=ref_expl,
            range_status_explanation=status_expl,
            general_significance=gen_sig,
            single_abnormal_precaution=single_note,
            consultation_guidance=consult_guide,
            historical_context=hist_context,
            translation_fallback_used=param_fallback,
        )
        param_explanations.append(p_exp)
        important_items.append(f"{loc_name} ({canon_name}): {val_text} {unit_display} — {status_expl}")

        if outside_flag is True:
            outside_items.append(
                tpl["outside_summary_item"].format(
                    loc_name=loc_name,
                    en_name=canon_name,
                    val=val_text,
                    unit=unit_display,
                    status_label=status_expl,
                    ref_range=ref_range_display or "-",
                )
            )
            significance_summary.append(f"{loc_name}: {gen_sig} {single_note}")

    rep_date_label = (
        measurements[0].measured_at.strftime("%Y-%m-%d")
        if measurements and measurements[0].measured_at
        else report_uploaded_at.strftime("%Y-%m-%d")
    )

    if not measurements:
        overview = tpl["overview_no_measurements"].format(filename=report_filename)
    else:
        overview = (
            tpl["overview_header"].format(
                filename=report_filename,
                date_str=rep_date_label,
                total=len(measurements),
                confirmed_cnt=confirmed_count,
                outside_cnt=outside_count,
                uncertain_cnt=uncertain_count,
            )
            + " "
            + tpl["overview_verification_note"].format(ver_status=verification_status)
        )

    if not outside_items and confirmed_count > 0:
        significance_summary.append(tpl["no_outside_detected"])
    if uncertain_count > 0:
        significance_summary.append(tpl["uncertain_summary_note"].format(count=uncertain_count))

    next_steps = [
        tpl["next_step_confirm"] if uncertain_count > 0 else tpl["next_step_track"],
        tpl["next_step_verify"].format(ver_status=verification_status),
    ]
    urgent_notice = (
        tpl["urgent_guidance"].format(params="; ".join(critical_alert_names))
        if critical_alert_names
        else None
    )

    # Run deterministic Part 8 medical safety audit across all generated narratives
    all_narratives = [overview, disclaimer, tpl["doctor_guidance_standard"]]
    all_narratives.extend(significance_summary)
    all_narratives.extend(next_steps)
    if urgent_notice:
        all_narratives.append(urgent_notice)
    for pe in param_explanations:
        all_narratives.extend(
            [
                pe.what_it_measures,
                pe.parameter_meaning,
                pe.general_significance,
                pe.single_abnormal_precaution,
                pe.consultation_guidance,
            ]
        )
    enforce_medical_safety_guard(all_narratives)

    return GeneratedReportExplanation(
        report_id=report_id,
        patient_id=patient_id,
        language=language,
        explanation_version=EXPLANATION_ENGINE_VERSION,
        knowledge_base_version=kb_meta.version,
        source_measurement_ids=[m.measurement_id for m in measurements],
        disclaimer=disclaimer,
        overall_overview=overview,
        important_measurements=important_items,
        outside_reference_items=outside_items,
        terminology_explanations=param_explanations,
        possible_general_significance=significance_summary,
        historical_changes_summary=historical_lines,
        suggested_next_steps=next_steps,
        doctor_consultation_guidance=tpl["doctor_guidance_standard"],
        urgent_care_notice=urgent_notice,
        translation_provider_used=provider_used,
        translation_fallback_used=any_fallback,
        safety_check_passed=True,
    )
