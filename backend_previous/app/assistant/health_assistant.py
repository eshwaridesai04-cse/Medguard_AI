from typing import Any

SYMPTOM_GUIDANCE: dict[str, dict[str, Any]] = {
    "cold": {
        "titles": {"en": "Common Cold", "kn": "ಸಾಮಾನ್ಯ ಶೀತ", "hi": "सामान्य जुकाम"},
        "overview": {
            "en": "A mild viral infection of the nose and throat that typically improves in 5–7 days with rest and fluids.",
            "kn": "ಮೂಗು ಮತ್ತು ಗಂಟಲಿನ ಸೌಮ್ಯ ವೈರಲ್ ಸೋಂಕು; ವಿಶ್ರಾಂತಿ ಮತ್ತು ದ್ರವ ಆಹಾರದಿಂದ ಸಾಮಾನ್ಯವಾಗಿ 5–7 ದಿನಗಳಲ್ಲಿ ಗುಣವಾಗುತ್ತದೆ.",
            "hi": "नाक और गले का हल्का वायरल संक्रमण जो आमतौर पर आराम और तरल पदार्थों से 5–7 दिनों में ठीक हो जाता है।",
        },
        "self_care": {
            "en": [
                "Drink warm water, soups, or herbal fluids to stay hydrated.",
                "Inhale plain steam or use saline nasal drops for congestion.",
                "Get adequate sleep and avoid cold drafts or smoke.",
            ],
            "kn": [
                "ಬಿಸಿ ನೀರು, ಸೂಪ್ ಅಥವಾ ದ್ರವ ಪಾನೀಯಗಳನ್ನು ಕುಡಿಯಿರಿ.",
                "ಮೂಗು ಕಟ್ಟಿದರೆ ಹಬೆ (steam) ತೆಗೆದುಕೊಳ್ಳಿ ಅಥವಾ ಸಲೈನ್ ನೇಸಲ್ ಡ್ರಾಪ್ಸ್ ಬಳಸಿ.",
                "ಸಾಕಷ್ಟು ವಿಶ್ರಾಂತಿ ಪಡೆಯಿರಿ.",
            ],
            "hi": [
                "गुनगुना पानी, सूप और पर्याप्त तरल पदार्थ लें।",
                "नाक बंद होने पर भाप लें या सलाइन नेजल ड्रॉप्स का उपयोग करें।",
                "पर्याप्त आराम और नींद लें।",
            ],
        },
        "medicine_precautions": {
            "en": "Do not self-medicate with antibiotics—colds are usually viral. Ask a qualified pharmacist or doctor before taking decongestants, especially if you have high blood pressure or are pregnant.",
            "kn": "ಶೀತಕ್ಕೆ ಸ್ವಯಂಪ್ರೇರಿತವಾಗಿ ಆಂಟಿಬಯೋಟಿಕ್ಸ್ ತೆಗೆದುಕೊಳ್ಳಬೇಡಿ. ಯಾವುದೇ ಔಷಧಿ ತೆಗೆದುಕೊಳ್ಳುವ ಮೊದಲು ವೈದ್ಯರು ಅಥವಾ ಫಾರ್ಮಸಿಸ್ಟ್ ಸಲಹೆ ಪಡೆಯಿರಿ.",
            "hi": "जुकाम के लिए बिना सलाह एंटीबायोटिक्स न लें। किसी भी दवा से पहले योग्य डॉक्टर या फार्मासिस्ट से पूछें, खासकर यदि आपको बीपी की समस्या है।",
        },
        "see_doctor_when": {
            "en": "Consult a doctor if symptoms last over 10 days, you develop high fever, ear pain, wheezing, or shortness of breath.",
            "kn": "10 ದಿನಗಳಿಗಿಂತ ಹೆಚ್ಚು ಶೀತವಿದ್ದರೆ, ಹೆಚ್ಚು ಜ್ವರ, ಕಿವಿ ನೋವು ಅಥವಾ ಉಸಿರಾಟದ ತೊಂದರೆ ಇದ್ದರೆ ವೈದ್ಯರನ್ನು ಭೇಟಿ ಮಾಡಿ.",
            "hi": "यदि लक्षण 10 दिन से अधिक रहें, तेज बुखार हो, कान में दर्द हो या सांस लेने में दिक्कत हो तो डॉक्टर से मिलें।",
        },
    },
    "fever": {
        "titles": {"en": "Fever", "kn": "ಜ್ವರ", "hi": "बुखार"},
        "overview": {
            "en": "Fever is the body's natural immune response to an infection or inflammation, rather than a disease itself.",
            "kn": "ಜ್ವರವು ಕಾಯಿಲೆಯಲ್ಲ; ಸೋಂಕಿನ ವಿರುದ್ಧ ದೇಹವು ಹೋರಾಡುವ ನೈಸರ್ಗಿಕ ಪ್ರತಿಕ್ರಿಯೆಯಾಗಿದೆ.",
            "hi": "बुखार कोई अलग बीमारी नहीं, बल्कि संक्रमण से लड़ने के लिए शरीर की प्राकृतिक प्रतिक्रिया है।",
        },
        "self_care": {
            "en": [
                "Monitor temperature every 4–6 hours and stay well hydrated with water or ORS.",
                "Wear light, breathable cotton clothing and rest in a cool room.",
                "Use lukewarm (not ice-cold) sponging if uncomfortable.",
            ],
            "kn": [
                "4–6 ಗಂಟೆಗಳಿಗೊಮ್ಮೆ ತಾಪಮಾನ ಅಳೆಯಿರಿ ಮತ್ತು ORS ಅಥವಾ ನೀರು ಕುಡಿಯಿರಿ.",
                "ತೆಳುವಾದ ಹತ್ತಿ ಬಟ್ಟೆ ಧರಿಸಿ ವಿಶ್ರಾಂತಿ ಪಡೆಯಿರಿ.",
                "ಅತಿಯಾದ ಉಷ್ಣತೆಯಿದ್ದರೆ ಉಗುರುಬೆಚ್ಚಗಿನ ನೀರಿನಿಂದ ಒರೆಸಿ.",
            ],
            "hi": [
                "हर 4–6 घंटे में तापमान जांचें और पानी या ORS पीते रहें।",
                "हल्के सूती कपड़े पहनें और आराम करें।",
                "आराम के लिए गुनगुने पानी की पट्टी का उपयोग कर सकते हैं।",
            ],
        },
        "medicine_precautions": {
            "en": "We do not prescribe tablets or dosages automatically. Avoid combining multiple fever medicines with overlapping ingredients, and consult a doctor or pharmacist—especially for children, elderly patients, or liver/kidney conditions.",
            "kn": "ನಾವು ಸ್ವಯಂಚಾಲಿತವಾಗಿ ಮಾತ್ರೆ ಅಥವಾ ಪ್ರಮಾಣವನ್ನು ಸೂಚಿಸುವುದಿಲ್ಲ. ಒಂದೇ ರೀತಿಯ ಔಷಧಿಗಳನ್ನು ಬೆರೆಸಬೇಡಿ; ಮಕ್ಕಳು ಅಥವಾ ಹಿರಿಯರಿಗೆ ವೈದ್ಯರ ಸಲಹೆ ಕಡ್ಡಾಯ.",
            "hi": "हम स्वचालित रूप से कोई दवा या खुराक नहीं लिखते। अलग-अलग दवाओं को मिलाकर न लें और बच्चों या बुजुर्गों के लिए डॉक्टर या फार्मासिस्ट से सलाह अवश्य लें।",
        },
        "see_doctor_when": {
            "en": "Seek prompt medical care for fever above 103°F (39.4°C), fever lasting more than 3 days, stiff neck, severe headache, confusion, rash, or persistent vomiting.",
            "kn": "103°F ಗಿಂತ ಹೆಚ್ಚಿನ ಜ್ವರ, 3 ದಿನಗಳಿಗಿಂತ ಹೆಚ್ಚು ಜ್ವರ, ತೀವ್ರ ತಲೆನೋವು, ಕುತ್ತಿಗೆ ಬಿಗಿತ ಅಥವಾ ವಾಂತಿ ಇದ್ದರೆ ತಕ್ಷಣ ವೈದ್ಯರನ್ನು ಸಂಪರ್ಕಿಸಿ.",
            "hi": "103°F से अधिक बुखार, 3 दिन से ज्यादा बुखार, गर्दन में अकड़न, तेज सिरदर्द, चकत्ते या लगातार उल्टी होने पर तुरंत डॉक्टर से मिलें।",
        },
    },
    "cough": {
        "titles": {"en": "Cough", "kn": "ಕೆಮ್ಮು", "hi": "खांसी"},
        "overview": {
            "en": "Cough helps clear irritants, mucus, or airways following viral infections, dry air, or allergies.",
            "kn": "ಕೆಮ್ಮು ಶ್ವಾಸನಾಳದ ಕಫ ಅಥವಾ ಕಿರಿಕಿರಿಯನ್ನು ಹೊರಹಾಕಲು ಸಹಾಯ ಮಾಡುತ್ತದೆ.",
            "hi": "खांसी वायुमार्ग से बलगम या जलन पैदा करने वाले कणों को साफ करने में मदद करती है।",
        },
        "self_care": {
            "en": [
                "Sip warm fluids; warm honey-water may soothe throat irritation in adults and children over 1 year old.",
                "Elevate your head slightly with an extra pillow while resting.",
                "Avoid dusty air, smoke, and strong fragrances.",
            ],
            "kn": [
                "ಬಿಸಿ ನೀರು ಕುಡಿಯಿರಿ; 1 ವರ್ಷ ಮೇಲ್ಪಟ್ಟವರಿಗೆ ಬೆಚ್ಚಗಿನ ಜೇನುತುಪ್ಪ-ನೀರು ಗಂಟಲಿಗೆ ಹಿತವಾಗಬಹುದು.",
                "ಮಲಗುವಾಗ ತಲೆಯ ಕೆಳಗೆ ಹೆಚ್ಚುವರಿ ದಿಂಬು ಇರಿಸಿ.",
                "ಧೂಳು ಮತ್ತು ಹೊಗೆಯಿಂದ ದೂರವಿರಿ.",
            ],
            "hi": [
                "गुनगुने तरल पदार्थ पिएं; 1 वर्ष से अधिक उम्र के लिए गुनगुना पानी और शहद गले को आराम दे सकता है।",
                "सोते समय सिर को थोड़ा ऊंचा रखें।",
                "धूल और धुएं से बचें।",
            ],
        },
        "medicine_precautions": {
            "en": "Cough syrups vary by dry vs. productive (mucus) cough and are not suitable for young children without medical advice. Consult a pharmacist or physician first.",
            "kn": "ಒಣ ಕೆಮ್ಮು ಮತ್ತು ಕಫದ ಕೆಮ್ಮಿಗೆ ಬೇರೆ ಬೇರೆ ಔಷಧಿಗಳಿರುತ್ತವೆ. ವೈದ್ಯರು ಅಥವಾ ಫಾರ್ಮಸಿಸ್ಟ್ ಸಲಹೆ ಇಲ್ಲದೆ ಸಿರಪ್ ಬಳಸಬೇಡಿ.",
            "hi": "सूखी और बलगम वाली खांसी की दवाएं अलग होती हैं। बिना डॉक्टर या फार्मासिस्ट की सलाह के कफ सिरप न लें।",
        },
        "see_doctor_when": {
            "en": "See a doctor if cough lasts over 2–3 weeks, produces blood/rust-colored mucus, or comes with chest pain, wheezing, or unexplained weight loss.",
            "kn": "2–3 ವಾರಗಳಿಗಿಂತ ಹೆಚ್ಚು ಕೆಮ್ಮು ಇದ್ದರೆ, ಕಫದಲ್ಲಿ ರಕ್ತ ಕಂಡರೆ ಅಥವಾ ಉಸಿರಾಟದ ತೊಂದರೆ ಇದ್ದರೆ ವೈದ್ಯರನ್ನು ಭೇಟಿ ಮಾಡಿ.",
            "hi": "यदि खांसी 2–3 सप्ताह से अधिक रहे, बलगम में खून आए या सीने में दर्द व सांस फूलने की समस्या हो तो डॉक्टर से मिलें।",
        },
    },
    "body_pain": {
        "titles": {"en": "Body Pain & Fatigue", "kn": "ಮೈಕೈ ನೋವು ಮತ್ತು ಆಯಾಸ", "hi": "बदन दर्द और थकान"},
        "overview": {
            "en": "Generalized muscle aches often accompany viral recovery, physical strain, dehydration, or low vitamin levels.",
            "kn": "ಮೈಕೈ ನೋವು ಸಾಮಾನ್ಯವಾಗಿ ವೈರಲ್ ಜ್ವರದ ನಂತರ, ಶ್ರಮ, ನೀರಿನ ಕೊರತೆ ಅಥವಾ ವಿಟಮಿನ್ ಕೊರತೆಯಿಂದ ಬರಬಹುದು.",
            "hi": "बदन दर्द अक्सर वायरल संक्रमण, शारीरिक थकान, पानी की कमी या विटामिन की कमी से हो सकता है।",
        },
        "self_care": {
            "en": [
                "Rest the muscles, hydrate adequately, and eat balanced nutrient-rich meals.",
                "Gentle stretching or warm compresses can ease localized muscle stiffness.",
            ],
            "kn": [
                "ಸಾಕಷ್ಟು ವಿಶ್ರಾಂತಿ ಪಡೆಯಿರಿ, ನೀರು ಕುಡಿಯಿರಿ ಮತ್ತು ಪೌಷ್ಟಿಕ ಆಹಾರ ಸೇವಿಸಿ.",
                "ಬಿಸಿ ಶಾಖ ನೀಡುವುದರಿಂದ ಸ್ನಾಯುಗಳ ಬಿಗಿತ ಕಡಿಮೆಯಾಗಬಹುದು.",
            ],
            "hi": [
                "पर्याप्त आराम करें, पानी पिएं और संतुलित आहार लें।",
                "हल्की गर्म सिकाई से मांसपेशियों की जकड़न में आराम मिल सकता है।",
            ],
        },
        "medicine_precautions": {
            "en": "Pain relievers (like NSAIDs) can irritate the stomach or strain kidneys if overused. Always check with a doctor or pharmacist before taking pain medication.",
            "kn": "ನೋವು ನಿವಾರಕ ಮಾತ್ರೆಗಳನ್ನು ಅತಿಯಾಗಿ ತೆಗೆದುಕೊಳ್ಳುವುದರಿಂದ ಹೊಟ್ಟೆ ಅಥವಾ ಕಿಡ್ನಿಗೆ ತೊಂದರೆಯಾಗಬಹುದು. ವೈದ್ಯರ ಸಲಹೆ ಪಡೆಯಿರಿ.",
            "hi": "दर्द निवारक दवाओं का अधिक उपयोग पेट या गुर्दे को नुकसान पहुंचा सकता है। दवा लेने से पहले डॉक्टर या फार्मासिस्ट से सलाह लें।",
        },
        "see_doctor_when": {
            "en": "Consult a doctor if body pain is severe, localized with swelling/redness, accompanied by persistent fever, or limits daily movement.",
            "kn": "ತೀವ್ರ ನೋವು, ಊತ, ಕೆಂಪಾಗುವಿಕೆ ಅಥವಾ ನಿರಂತರ ಜ್ವರವಿದ್ದರೆ ವೈದ್ಯರನ್ನು ಸಂಪರ್ಕಿಸಿ.",
            "hi": "यदि दर्द बहुत तेज हो, सूजन या लालिमा हो, या लगातार बुखार बना रहे तो डॉक्टर को दिखाएं।",
        },
    },
}

DISCLAIMER = {
    "en": "Educational guidance only: MUDGUARD AI does not diagnose diseases or prescribe medicines/dosages. Always consult a qualified doctor or pharmacist.",
    "kn": "ಶೈಕ್ಷಣಿಕ ಮಾಹಿತಿ ಮಾತ್ರ: MUDGUARD AI ರೋಗನಿರ್ಣಯ ಮಾಡುವುದಿಲ್ಲ ಅಥವಾ ಔಷಧಿ ಪ್ರಮಾಣವನ್ನು ಸೂಚಿಸುವುದಿಲ್ಲ. ಅರ್ಹ ವೈದ್ಯರು ಅಥವಾ ಫಾರ್ಮಸಿಸ್ಟ್ ಅನ್ನು ಸಂಪರ್ಕಿಸಿ.",
    "hi": "केवल शैक्षणिक जानकारी: MUDGUARD AI किसी बीमारी का निदान नहीं करता और न ही दवा या खुराक लिखता है। कृपया योग्य डॉक्टर या फार्मासिस्ट से परामर्श करें।",
}


def list_assistant_topics(lang: str = "en") -> list[dict[str, Any]]:
    lang_code = lang if lang in ("en", "kn", "hi") else "en"
    items = []
    for key, data in SYMPTOM_GUIDANCE.items():
        items.append(
            {
                "topic_key": key,
                "title": data["titles"][lang_code],
                "overview": data["overview"][lang_code],
                "self_care": data["self_care"][lang_code],
                "medicine_precautions": data["medicine_precautions"][lang_code],
                "see_doctor_when": data["see_doctor_when"][lang_code],
            }
        )
    return items


def answer_health_question(query: str, lang: str = "en") -> dict[str, Any]:
    lang_code = lang if lang in ("en", "kn", "hi") else "en"
    q = query.lower()

    matched_key = None
    keyword_map = {
        "cold": ("cold", "sneez", "runny nose", "congestion", "ಶೀತ", "जुकाम"),
        "fever": ("fever", "temperature", "chills", "ಜ್ವರ", "बुखार"),
        "cough": ("cough", "throat", "mucus", "ಕೆಮ್ಮು", "खांसी"),
        "body_pain": ("pain", "ache", "fatigue", "tired", "weak", "ನೋವು", "दर्द", "थकान"),
    }
    for key, kws in keyword_map.items():
        if any(kw in q for kw in kws):
            matched_key = key
            break

    if matched_key:
        topic = SYMPTOM_GUIDANCE[matched_key]
        return {
            "matched_topic": matched_key,
            "language": lang_code,
            "title": topic["titles"][lang_code],
            "overview": topic["overview"][lang_code],
            "self_care": topic["self_care"][lang_code],
            "medicine_precautions": topic["medicine_precautions"][lang_code],
            "see_doctor_when": topic["see_doctor_when"][lang_code],
            "disclaimer": DISCLAIMER[lang_code],
        }

    fallback = {
        "en": (
            "I can share calm educational guidance on common symptoms like cold, fever, cough, and body pain. "
            "For specific symptoms, lab values, or medication questions, please consult a qualified doctor or pharmacist."
        ),
        "kn": (
            "ಶೀತ, ಜ್ವರ, ಕೆಮ್ಮು ಮತ್ತು ಮೈಕೈ ನೋವುಗಳಂತಹ ಸಾಮಾನ್ಯ ಲಕ್ಷಣಗಳ ಬಗ್ಗೆ ನಾನು ಶೈಕ್ಷಣಿಕ ಮಾಹಿತಿಯನ್ನು ನೀಡಬಲ್ಲೆ. "
            "ನಿರ್ದಿಷ್ಟ ಲಕ್ಷಣಗಳು ಅಥವಾ ಔಷಧಿ ಪ್ರಶ್ನೆಗಳಿಗೆ ಅರ್ಹ ವೈದ್ಯರನ್ನು ಸಂಪರ್ಕಿಸಿ."
        ),
        "hi": (
            "मैं जुकाम, बुखार, खांसी और बदन दर्द जैसे सामान्य लक्षणों की शैक्षणिक जानकारी दे सकता हूं। "
            "किसी विशेष समस्या या दवा के लिए कृपया योग्य डॉक्टर या फार्मासिस्ट से सलाह लें।"
        ),
    }
    return {
        "matched_topic": None,
        "language": lang_code,
        "title": "General Health Guidance",
        "overview": fallback[lang_code],
        "self_care": [],
        "medicine_precautions": "",
        "see_doctor_when": "",
        "disclaimer": DISCLAIMER[lang_code],
    }
