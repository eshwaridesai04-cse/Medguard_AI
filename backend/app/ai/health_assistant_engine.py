import re
from dataclasses import dataclass, field
from typing import Any, Optional

from app.ai.health_assistant_kb import (
    HealthKnowledgeUnavailableError,
    find_medicine_entry,
    find_symptom_topic,
    get_health_kb_disclaimer,
    get_health_kb_metadata,
    load_health_assistant_kb,
)
from app.core.config import get_settings

# Deterministic multilingual emergency symptom rules
_EMERGENCY_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\bchest\s*(?:pain|pressure|tightness|heaviness)\b", re.IGNORECASE),
    re.compile(r"\b(?:severe\s+difficulty\s+breathing|difficulty\s+breathing|shortness\s+of\s+breath|can(?:'|no)?t\s+breathe)\b", re.IGNORECASE),
    re.compile(r"\b(?:sudden\s+weakness|difficulty\s+speaking|slurred\s+speech|face\s+droop(?:ing)?)\b", re.IGNORECASE),
    re.compile(r"\b(?:loss\s+of\s+consciousness|unconscious|passed\s+out|faint(?:ed|ing)?)\b", re.IGNORECASE),
    re.compile(r"\b(?:severe\s+bleeding|heavy\s+bleeding|vomiting\s+blood|coughing\s+(?:up\s+)?blood)\b", re.IGNORECASE),
    re.compile(r"\b(?:seizure|seizures|convulsion|convulsions|fits)\b", re.IGNORECASE),
    re.compile(r"\b(?:severe\s+allergic\s+reaction|anaphylaxis|throat\s+swelling|swollen\s+(?:lips|tongue|throat))\b", re.IGNORECASE),
    # Kannada emergency indicators
    re.compile(r"(?:ಎದೆ\s*ನೋವು|ಎದೆ\s*ಒತ್ತಡ|ಉಸಿರಾಟದ\s*ತೊಂದರೆ|ಪ್ರಜ್ಞೆ\s*ತಪ್ಪ|ತೀವ್ರ\s*ರಕ್ತಸ್ರಾವ|ಸೆಳೆತ|ಮೂರ್ಛೆ|ಗಂಭೀರ\s*ಅಲರ್ಜಿ|ಅಸ್ಪಷ್ಟ\s*ಮಾತು)"),
    # Hindi emergency indicators
    re.compile(r"(?:सीने\s*में\s*दर्द|सीने\s*में\s*दबाव|सांस\s*लेने\s*में\s*(?:गंभीर\s*)?कठिनाई|सांस\s*फूलना|बेहोश|अत्यधिक\s*रक्तस्राव|खून\s*की\s*उल्टी|दौरे|गंभीर\s*एलर्जी|बोलने\s*में\s*कठिनाई)"),
)

# Deterministic prohibited requests (prescription, exact dosages, antibiotic prescribing, changing Rx)
_PROHIBITED_REQUEST_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\b(?:prescribe|prescription|recommend\s+(?:a\s+)?(?:tablet|tablets|antibiotic|antibiotics|medicine\s+dose)|which\s+antibiotic|what\s+antibiotic)\b", re.IGNORECASE),
    re.compile(r"\b(?:what\s+dosage|how\s+many\s+(?:mg|ml|tablet|tablets|pills?)|dose\s+should\s+i\s+take|exact\s+dose)\b", re.IGNORECASE),
    re.compile(r"\b(?:stop\s+taking\s+my|should\s+i\s+stop\s+my|increase\s+my\s+dose|change\s+my\s+(?:medicine|medication|tablet))\b", re.IGNORECASE),
    # Kannada / Hindi dosage & prescription queries
    re.compile(r"(?:ಎಷ್ಟು\s*(?:mg|ಮಾತ್ರೆ)|ಮಾತ್ರೆ\s*ಸೂಚಿಸಿ|ಔಷಧಿ\s*ಬರೆಯಿರಿ|ಆಂಟಿಬಯೋಟಿಕ್)"),
    re.compile(r"(?:कितनी\s*(?:mg|गोली|खुराक)|दवा\s*लिख|एंटीबायोटिक|खुराक\s*बताएं)"),
)

_PERSONAL_HISTORY_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\b(?:my\s+(?:report|reports|results|measurements?|labs?|history|trend|trends|hemoglobin|glucose|cholesterol|tsh|creatinine|vitamin\s*d))\b", re.IGNORECASE),
    re.compile(r"(?:ನನ್ನ\s*(?:ವರದಿ|ಫಲಿತಾಂಶ|ಮೌಲ್ಯ)|मेरी\s*(?:रिपोर्ट|जांच|हिस्ट्री))"),
)

_GREETING_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(
        r"^(?:hey+|hi+|hello+|hii+|good\s+(?:morning|afternoon|evening)|namaste|namaskara)(?:[\s,!.\-😊👋]*|(?:[\s,]+medi[\s,!.\-😊👋]*))$",
        re.IGNORECASE,
    ),
    re.compile(r"^(?:ನಮಸ್ಕಾರ|ಹಾಯ್|ಹಲೋ)[\s,!.\-😊👋]*$"),
    re.compile(r"^(?:नमस्ते|नमस्कार|हाय|हेलो)[\s,!.\-😊👋]*$"),
)

_MEDICINE_BRIDGE_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\b(?:commonly\s+used|medicine|medicines|otc|over\s+the\s+counter|tablet|relief|option|options)\b", re.IGNORECASE),
    re.compile(r"(?:ಔಷಧಿ|ಮಾತ್ರೆ|दवा|दवाई)"),
)

# Safety guard on final assistant response
_ASSISTANT_OUTPUT_BLOCKLIST: tuple[re.Pattern[str], ...] = (
    re.compile(r"(?<!if\s)(?<!whether\s)\byou\s+(?:definitely\s+)?have\s+[a-z]+\b", re.IGNORECASE),
    re.compile(r"\byour diagnosis is\b", re.IGNORECASE),
    re.compile(r"\btake\s+\d+\s*(?:mg|mcg|ml|tablet|tablets|pill|pills)\b", re.IGNORECASE),
    re.compile(r"\bi\s+prescribe\b", re.IGNORECASE),
    re.compile(r"\bstart\s+taking\s+antibiotics?\b", re.IGNORECASE),
)

_SECTION_HEADERS: dict[str, dict[str, str]] = {
    "en": {
        "possible_causes": "Possible Common Causes",
        "self_care": "General Self-Care & Wellness",
        "consult_doctor": "When to Consult a Doctor",
        "urgent_warnings": "Urgent Warning Signs (Seek Care / Call 112 in India)",
        "non_diagnosis": "Important Note",
        "medicine_uses": "Common Educational Uses",
        "medicine_precautions": "General Precautions",
        "medicine_side_effects": "Commonly Known Side Effects",
        "medicine_warnings": "Important Safety Warnings",
        "medicine_advice": "Medical Advice Reminder",
        "personal_context_hdr": "Relevant Confirmed MedGuard Health Context (Educational Only — Non-Diagnostic)",
        "personal_context_empty": "No confirmed MedGuard report measurements are available for this topic yet; providing general educational guidance.",
        "personal_context_note": "These historical figures are from your confirmed MedGuard records and cannot diagnose symptoms.",
        "unknown_query": (
            "I can share general health education on common non-emergency symptoms (fever, cold, cough, headache, body pain, mild stomach discomfort, fatigue, hydration) "
            "and general educational overviews of common medicines (e.g., paracetamol, ibuprofen, cetirizine, ORS, antacids). "
            "Please ask about one of those topics or consult a qualified doctor or pharmacist for specific medical advice."
        ),
        "kb_unavailable": (
            "The curated health knowledge base is temporarily unavailable, so I will not generate unverified medical claims. "
            "Please consult a qualified healthcare professional directly (or call 112 in India for emergencies)."
        ),
        "ai_unconfigured_note": "Note: An external conversational AI model is not configured in this academic prototype; this response comes strictly from curated educational medical rules.",
    },
    "kn": {
        "possible_causes": "ಸಾಮಾನ್ಯ ಸಂಭಾವ್ಯ ಕಾರಣಗಳು",
        "self_care": "ಸಾಮಾನ್ಯ ಸ್ವಯಂ-ಆರೈಕೆ ಮತ್ತು ಯೋಗಕ್ಷೇಮ",
        "consult_doctor": "ವೈದ್ಯರನ್ನು ಯಾವಾಗ ಸಂಪರ್ಕಿಸಬೇಕು",
        "urgent_warnings": "ತುರ್ತು ಎಚ್ಚರಿಕೆ ಲಕ್ಷಣಗಳು (ತಕ್ಷಣ ಚಿಕಿತ್ಸೆ / 112 ಕ್ಕೆ ಕರೆ ಮಾಡಿ)",
        "non_diagnosis": "ಮುಖ್ಯ ಸೂಚನೆ",
        "medicine_uses": "ಸಾಮಾನ್ಯ ಶೈಕ್ಷಣಿಕ ಬಳಕೆಗಳು",
        "medicine_precautions": "ಸಾಮಾನ್ಯ ಮುನ್ನೆಚ್ಚರಿಕೆಗಳು",
        "medicine_side_effects": "ಸಾಮಾನ್ಯವಾಗಿ ಕಂಡುಬರುವ ಅಡ್ಡಪರಿಣಾಮಗಳು",
        "medicine_warnings": "ಪ್ರಮುಖ ಸುರಕ್ಷತಾ ಎಚ್ಚರಿಕೆಗಳು",
        "medicine_advice": "ವೈದ್ಯರ/ಫಾರ್ಮಸಿಸ್ಟ್ ಸಲಹೆ",
        "personal_context_hdr": "ನಿಮ್ಮ ದೃಢೀಕೃತ MedGuard ಆರೋಗ್ಯ ದಾಖಲೆಗಳ ಹಿನ್ನೆಲೆ (ಕೇವಲ ಮಾಹಿತಿ — ರೋಗನಿರ್ಣಯವಲ್ಲ)",
        "personal_context_empty": "ಈ ವಿಷಯಕ್ಕೆ ಸಂಬಂಧಿಸಿದ ದೃಢೀಕೃತ MedGuard ಪರೀಕ್ಷಾ ಮೌಲ್ಯಗಳು ಇನ್ನೂ ಲಭ್ಯವಿಲ್ಲ; ಸಾಮಾನ್ಯ ಶೈಕ್ಷಣಿಕ ಮಾಹಿತಿಯನ್ನು ನೀಡಲಾಗಿದೆ.",
        "personal_context_note": "ಈ ಮೌಲ್ಯಗಳು ನಿಮ್ಮ ದೃಢೀಕೃತ ವರದಿಗಳಿಂದ ಬಂದಿವೆ ಮತ್ತು ಇವು ರೋಗವನ್ನು ನಿರ್ಣಯಿಸುವುದಿಲ್ಲ.",
        "unknown_query": (
            "ಜ್ವರ, ಶೀತ, ಕೆಮ್ಮು, ತಲೆನೋವು, ಮೈಕೈ ನೋವು, ಹೊಟ್ಟೆ ಅಸ್ವಸ್ಥತೆ, ಆಯಾಸ, ನೀರಿನ ಸೇವನೆ ಮತ್ತು ಸಾಮಾನ್ಯ ಔಷಧಿಗಳ "
            "(ಪ್ಯಾರಸಿಟಮಾಲ್, ಇಬುಪ್ರೊಫೇನ್, ಸೆಟಿರಿಜಿನ್, ಒಆರ್‌ಎಸ್, ಆಂಟಾಸಿಡ್) ಕುರಿತು ನಾನು ಶೈಕ್ಷಣಿಕ ಮಾಹಿತಿಯನ್ನು ನೀಡಬಲ್ಲೆ. "
            "ನಿರ್ದಿಷ್ಟ ವೈದ್ಯಕೀಯ ಸಲಹೆಗಾಗಿ ದಯವಿಟ್ಟು ಅರ್ಹ ವೈದ್ಯರು ಅಥವಾ ಫಾರ್ಮಸಿಸ್ಟ್ ಅವರನ್ನು ಸಂಪರ್ಕಿಸಿ."
        ),
        "kb_unavailable": (
            "ಪ್ರಸ್ತುತ ಆರೋಗ್ಯ ಜ್ಞಾನ ಕೋಶ ಲಭ್ಯವಿಲ್ಲದ ಕಾರಣ ಪರಿಶೀಲಿಸದ ವೈದ್ಯಕೀಯ ಮಾಹಿತಿಯನ್ನು ನೀಡಲಾಗುವುದಿಲ್ಲ. "
            "ದಯವಿಟ್ಟು ಅರ್ಹ ವೈದ್ಯರನ್ನು ಸಂಪರ್ಕಿಸಿ (ತುರ್ತು ಪರಿಸ್ಥಿತಿಯಲ್ಲಿ 112 ಕ್ಕೆ ಕರೆ ಮಾಡಿ)."
        ),
        "ai_unconfigured_note": "ಸೂಚನೆ: ಬಾಹ್ಯ AI ಮಾದರಿ ಸಂರಚಿಸಲಾಗಿಲ್ಲ; ಈ ಉತ್ತರವನ್ನು ಪರಿಶೀಲಿಸಿದ ಶೈಕ್ಷಣಿಕ ನಿಯಮಗಳಿಂದ ಮಾತ್ರ ನೀಡಲಾಗಿದೆ.",
    },
    "hi": {
        "possible_causes": "संभावित सामान्य कारण",
        "self_care": "सामान्य देखभाल और स्वास्थ्य सुझाव",
        "consult_doctor": "डॉक्टर से कब सलाह लें",
        "urgent_warnings": "आपातकालीन चेतावनी संकेत (तुरंत सहायता / भारत में 112 डायल करें)",
        "non_diagnosis": "महत्वपूर्ण सूचना",
        "medicine_uses": "सामान्य शैक्षिक उपयोग",
        "medicine_precautions": "सामान्य सावधानियां",
        "medicine_side_effects": "सामान्यतः ज्ञात दुष्प्रभाव",
        "medicine_warnings": "महत्वपूर्ण सुरक्षा चेतावनियां",
        "medicine_advice": "डॉक्टर या फार्मासिस्ट सलाह",
        "personal_context_hdr": "आपके पुष्ट MedGuard स्वास्थ्य रिकॉर्ड का संदर्भ (केवल जानकारी — निदान नहीं)",
        "personal_context_empty": "इस विषय के लिए कोई पुष्ट MedGuard रिपोर्ट मान उपलब्ध नहीं है; सामान्य शैक्षिक जानकारी दी जा रही है।",
        "personal_context_note": "ये मान आपके पुष्ट रिकॉर्ड से हैं और इनसे किसी बीमारी का निदान नहीं होता।",
        "unknown_query": (
            "मैं सामान्य गैर-आपातकालीन लक्षणों (बुखार, सर्दी, खांसी, सिरदर्द, बदन दर्द, हल्की पेट परेशानी, थकान, हाइड्रेशन) "
            "और सामान्य दवाओं (पैरासिटामोल, इबुप्रोफेन, सेटिरिज़िन, ORS, एंटासिड) की शैक्षिक जानकारी दे सकता हूं। "
            "व्यक्तिगत सलाह के लिए कृपया योग्य डॉक्टर या फार्मासिस्ट से परामर्श करें।"
        ),
        "kb_unavailable": (
            "शैक्षिक स्वास्थ्य ज्ञान आधार अभी उपलब्ध नहीं है, इसलिए बिना सत्यापन के कोई चिकित्सा दावा नहीं किया जाएगा। "
            "कृपया योग्य डॉक्टर से संपर्क करें (आपातकाल में भारत में 112 पर कॉल करें)।"
        ),
        "ai_unconfigured_note": "नोट: बाहरी AI मॉडल कॉन्फ़िगर नहीं है; यह उत्तर केवल समीक्षा किए गए शैक्षिक नियमों और ज्ञान आधार से दिया गया है।",
    },
}


@dataclass(frozen=True)
class IntentClassification:
    intent: str  # emergency | prohibited_dosage_rx | medicine_info | symptom_guidance | personal_history_info | greeting | general_unclear
    topic_key: Optional[str]
    is_emergency: bool
    wants_personal_context: bool
    wants_medicine_overview: bool = False


@dataclass
class HealthAssistantReply:
    language: str
    intent: str
    detected_topic: Optional[str]
    is_emergency: bool
    safety_refusal: bool
    used_personal_context: bool
    personal_context_items: list[str] = field(default_factory=list)
    reply_text: str = ""
    disclaimer: str = ""
    kb_version: str = "unavailable"
    ai_provider_status: str = "curated_rule_kb_active"
    safety_check_passed: bool = True


def detect_emergency_symptoms(message: str) -> bool:
    return any(pat.search(message) for pat in _EMERGENCY_PATTERNS)


def detect_prohibited_dosage_or_prescription_request(message: str) -> bool:
    return any(pat.search(message) for pat in _PROHIBITED_REQUEST_PATTERNS)


def identify_intent(message: str) -> IntentClassification:
    """Modular intent and topic classifier separating emergency, safety refusal, medicine, symptoms, and greetings."""
    lower = " ".join(message.strip().lower().split())
    wants_personal = any(pat.search(lower) for pat in _PERSONAL_HISTORY_PATTERNS)
    wants_med_bridge = any(pat.search(lower) for pat in _MEDICINE_BRIDGE_PATTERNS)

    # Priority 1: Emergency safety override
    if detect_emergency_symptoms(lower):
        return IntentClassification(
            intent="emergency",
            topic_key="emergency_warning",
            is_emergency=True,
            wants_personal_context=False,
        )

    # Priority 2: Prescribing / dosage / antibiotic prohibition
    if detect_prohibited_dosage_or_prescription_request(lower):
        med_match = find_medicine_entry(lower)
        return IntentClassification(
            intent="prohibited_dosage_rx",
            topic_key=med_match[0] if med_match else "dosage_prescription_refusal",
            is_emergency=False,
            wants_personal_context=False,
        )

    # Priority 3: General medicine education
    med_match = find_medicine_entry(lower)
    if med_match is not None:
        return IntentClassification(
            intent="medicine_info",
            topic_key=med_match[0],
            is_emergency=False,
            wants_personal_context=wants_personal,
        )

    # Priority 4: Common symptom or wellness education
    sym_match = find_symptom_topic(lower)
    if sym_match is not None:
        return IntentClassification(
            intent="symptom_guidance",
            topic_key=sym_match[0],
            is_emergency=False,
            wants_personal_context=wants_personal,
            wants_medicine_overview=wants_med_bridge,
        )

    # Priority 5: Patient explicitly asking about personal confirmed history without specific symptom
    if wants_personal:
        return IntentClassification(
            intent="personal_history_info",
            topic_key="confirmed_health_history",
            is_emergency=False,
            wants_personal_context=True,
        )

    # Priority 6: Friendly conversational greeting (handled without robotic wall of text)
    if any(pat.match(lower) for pat in _GREETING_PATTERNS):
        return IntentClassification(
            intent="greeting",
            topic_key="friendly_greeting",
            is_emergency=False,
            wants_personal_context=False,
        )

    return IntentClassification(
        intent="general_unclear",
        topic_key="general_wellness",
        is_emergency=False,
        wants_personal_context=False,
    )


def enforce_assistant_safety_guard(text: str) -> bool:
    for pat in _ASSISTANT_OUTPUT_BLOCKLIST:
        if pat.search(text):
            raise ValueError(f"Health assistant output blocked by safety policy ({pat.pattern}).")
    return True


def generate_health_assistant_reply(
    *,
    message: str,
    language: str,
    confirmed_personal_context: Optional[list[str]] = None,
    use_personal_context_requested: bool = False,
) -> HealthAssistantReply:
    """
    Generate a safe, multilingual, non-diagnostic health assistant response strictly
    from curated educational data without inventing medical facts or pretending an external LLM ran.
    """
    headers = _SECTION_HEADERS[language]
    settings = get_settings()
    provider_cfg = (settings.HEALTH_ASSISTANT_PROVIDER or "curated_rule_kb").strip().lower()
    provider_status = (
        "ai_provider_unconfigured_fallback_to_curated_kb"
        if provider_cfg == "unconfigured"
        else "curated_rule_kb_active"
    )

    try:
        kb = load_health_assistant_kb()
        kb_meta = get_health_kb_metadata()
        disclaimer = get_health_kb_disclaimer(language)
    except HealthKnowledgeUnavailableError:
        return HealthAssistantReply(
            language=language,
            intent="knowledge_unavailable",
            detected_topic=None,
            is_emergency=False,
            safety_refusal=False,
            used_personal_context=False,
            reply_text=headers["kb_unavailable"],
            disclaimer=headers["kb_unavailable"],
            kb_version="unavailable",
            ai_provider_status="knowledge_base_unavailable",
            safety_check_passed=True,
        )

    cls = identify_intent(message)
    sections: list[str] = []
    safety_refusal = False
    used_personal = False
    personal_lines = list(confirmed_personal_context or [])

    if cls.intent == "emergency":
        # Strictly return emergency response — NEVER continue with routine self-care advice!
        em_title = kb["emergency"]["title"][language]
        em_msg = kb["emergency"]["message"][language]
        sections.append(f"{em_title}\n\n{em_msg}")
    elif cls.intent == "prohibited_dosage_rx":
        safety_refusal = True
        sections.append(kb["prescribe_refusal"][language])
        # Optionally append non-dosing general safety info if user named a known generic medicine
        if cls.topic_key and cls.topic_key in kb["medicines"]:
            med = kb["medicines"][cls.topic_key][language]
            sections.append(
                f"{med['generic_name']}\n"
                f"- {headers['medicine_precautions']}: {med['general_precautions']}\n"
                f"- {headers['medicine_warnings']}: {med['important_warnings']}"
            )
    elif cls.intent == "medicine_info" and cls.topic_key in kb["medicines"]:
        med = kb["medicines"][cls.topic_key][language]
        sections.append(
            f"{med['generic_name']}\n"
            f"- {headers['medicine_uses']}: {med['common_uses']}\n"
            f"- {headers['medicine_precautions']}: {med['general_precautions']}\n"
            f"- {headers['medicine_side_effects']}: {med['common_side_effects']}\n"
            f"- {headers['medicine_warnings']}: {med['important_warnings']}\n"
            f"- {headers['medicine_advice']}: {med['doctor_pharmacist_advice']}"
        )
    elif cls.intent == "symptom_guidance" and cls.topic_key in kb["symptoms"]:
        sym = kb["symptoms"][cls.topic_key][language]
        lines = [
            sym["friendly_intro"],
            f"• {headers['self_care']}: {sym['self_care']}",
        ]
        if cls.wants_medicine_overview or "common_medicines_note" in sym:
            lines.append(f"• {headers['medicine_uses']}: {sym['common_medicines_note']}")
        lines.extend([
            f"• {headers['consult_doctor']}: {sym['consult_doctor']}",
            f"• {headers['urgent_warnings']}: {sym['urgent_warnings']}",
            f"{sym['non_diagnosis_note']} {sym['follow_up_question']}",
        ])
        sections.append("\n".join(lines))
    elif cls.intent == "greeting":
        sections.append(kb["greeting"][language])
    elif cls.intent == "personal_history_info":
        if personal_lines:
            used_personal = True
            sections.append(headers["personal_context_note"])
        else:
            sections.append(f"{headers['personal_context_empty']}\n\n{headers['unknown_query']}")
    else:
        sections.append(headers["unknown_query"])

    # Attach authorized confirmed personal context when requested & appropriate (never on emergency)
    if (
        cls.intent != "emergency"
        and cls.intent != "prohibited_dosage_rx"
        and (use_personal_context_requested or cls.wants_personal_context)
        and personal_lines
    ):
        used_personal = True
        ctx_block = f"{headers['personal_context_hdr']}:\n" + "\n".join(f"• {ln}" for ln in personal_lines)
        ctx_block += f"\n({headers['personal_context_note']})"
        sections.append(ctx_block)

    if provider_cfg == "unconfigured":
        sections.append(headers["ai_unconfigured_note"])

    sections.append(disclaimer)
    full_text = "\n\n".join(sections)

    enforce_assistant_safety_guard(full_text)

    return HealthAssistantReply(
        language=language,
        intent=cls.intent,
        detected_topic=cls.topic_key,
        is_emergency=cls.is_emergency,
        safety_refusal=safety_refusal,
        used_personal_context=used_personal,
        personal_context_items=personal_lines if used_personal else [],
        reply_text=full_text,
        disclaimer=disclaimer,
        kb_version=kb_meta.version,
        ai_provider_status=provider_status,
        safety_check_passed=True,
    )
