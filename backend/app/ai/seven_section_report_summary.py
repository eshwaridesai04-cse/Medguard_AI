import re
from typing import Any, Optional

from app.ai.condition_matching import contains_sample_report_marker
from app.ai.medical_knowledge_base import get_kb_disclaimer, get_kb_parameter


_SECTION_TITLES = {
    "en": {
        "s1": "Let's Understand Your Report",
        "s2": "What Your Symptoms & Clinical Notes Show",
        "s3": "Understanding Your Test Results",
        "s4": "What These Findings Mean & Medical Words Made Simple",
        "s5": "What Should You Do Next?",
        "s6": "Follow-up & Next Visit",
        "s7": "When Should You Consult Your Doctor?",
    },
    "kn": {
        "s1": "ನಿಮ್ಮ ವರದಿಯನ್ನು ಸರಳವಾಗಿ ಅರ್ಥಮಾಡಿಕೊಳ್ಳೋಣ",
        "s2": "ನಿಮ್ಮ ಲಕ್ಷಣಗಳು ಮತ್ತು ವೈದ್ಯಕೀಯ ಟಿಪ್ಪಣಿಗಳು ಏನು ತೋರಿಸುತ್ತವೆ",
        "s3": "ನಿಮ್ಮ ಪರೀಕ್ಷಾ ಫಲಿತಾಂಶಗಳನ್ನು ಅರ್ಥಮಾಡಿಕೊಳ್ಳಿ",
        "s4": "ಈ ಫಲಿತಾಂಶಗಳ ಅರ್ಥ ಮತ್ತು ಸರಳ ವೈದ್ಯಕೀಯ ಪದಗಳು",
        "s5": "ನೀವು ಮುಂದೆ ಏನು ಮಾಡಬೇಕು?",
        "s6": "ಮುಂದಿನ ಭೇಟಿ ಮತ್ತು ಸಲಹೆಗಳು",
        "s7": "ನೀವು ಯಾವಾಗ ವೈದ್ಯರನ್ನು ಸಂಪರ್ಕಿಸಬೇಕು?",
    },
    "hi": {
        "s1": "आइए आपकी रिपोर्ट को सरल भाषा में समझें",
        "s2": "आपके लक्षण और क्लिनिकल नोट्स क्या बताते हैं",
        "s3": "अपने जांच परिणामों को समझें",
        "s4": "इन परिणामों का अर्थ और सरल चिकित्सा शब्द",
        "s5": "आगे आपको क्या करना चाहिए?",
        "s6": "फॉलो-अप और अगली जांच",
        "s7": "आपको डॉक्टर से कब परामर्श लेना चाहिए?",
    },
}

_NOT_MENTIONED = {
    "en": "Not mentioned in the uploaded report",
    "kn": "ಅಪ್‌ಲೋಡ್ ಮಾಡಿದ ವರದಿಯಲ್ಲಿ ಉಲ್ಲೇಖಿಸಲಾಗಿಲ್ಲ",
    "hi": "अपलोड की गई रिपोर्ट में उल्लेख नहीं है",
}
_RANGE_NOT_PROVIDED = {
    "en": "Reference range not provided",
    "kn": "ಉಲ್ಲೇಖ ಮಿತಿ ನೀಡಿಲ್ಲ",
    "hi": "संदर्भ सीमा नहीं दी गई",
}
_NO_TREATMENT_DOCUMENTED = {
    "en": "No specific treatment instructions were written in this uploaded report. Only your doctor can decide whether any medicine or treatment is needed.",
    "kn": "ಅಪ್‌ಲೋಡ್ ಮಾಡಿದ ವರದಿಯಲ್ಲಿ ನಿರ್ದಿಷ್ಟ ಚಿಕಿತ್ಸಾ ಸೂಚನೆಗಳನ್ನು ಬರೆಯಲಾಗಿಲ್ಲ. ಯಾವುದೇ ಔಷಧಿ ಅಥವಾ ಚಿಕಿತ್ಸೆ ಬೇಕೇ ಎಂಬುದನ್ನು ನಿಮ್ಮ ವೈದ್ಯರು ಮಾತ್ರ ನಿರ್ಧರಿಸಬಹುದು.",
    "hi": "इस अपलोड की गई रिपोर्ट में कोई विशिष्ट उपचार निर्देश नहीं लिखा गया है। किसी दवा या उपचार की आवश्यकता है या नहीं, यह केवल आपके डॉक्टर तय कर सकते हैं।",
}
_NO_FOLLOWUP_DOCUMENTED = {
    "en": "No specific follow-up date or interval was written in the uploaded report.",
    "kn": "ಅಪ್‌ಲೋಡ್ ಮಾಡಿದ ವರದಿಯಲ್ಲಿ ನಿರ್ದಿಷ್ಟ ಮುಂದಿನ ಭೇಟಿಯ ದಿನಾಂಕ ಅಥವಾ ಅವಧಿಯನ್ನು ಬರೆಯಲಾಗಿಲ್ಲ.",
    "hi": "अपलोड की गई रिपोर्ट में फॉलो-अप की कोई विशिष्ट तारीख या समय-अंतराल नहीं लिखा गया है।",
}
_UNCERTAIN_VALUE_MSG = {
    "en": "This result could not be read clearly from the uploaded report. Please check the original document or upload a clearer copy.",
    "kn": "ಅಪ್‌ಲೋಡ್ ಮಾಡಿದ ವರದಿಯಿಂದ ಈ ಫಲಿತಾಂಶವನ್ನು ಸ್ಪಷ್ಟವಾಗಿ ಓದಲು ಸಾಧ್ಯವಾಗಲಿಲ್ಲ. ದಯವಿಟ್ಟು ಮೂಲ ವರದಿಯನ್ನು ಪರಿಶೀಲಿಸಿ ಅಥವಾ ಸ್ಪಷ್ಟವಾದ ಪ್ರತಿಯನ್ನು ಅಪ್‌ಲೋಡ್ ಮಾಡಿ.",
    "hi": "अपलोड की गई रिपोर्ट से यह परिणाम स्पष्ट रूप से पढ़ा नहीं जा सका। कृपया मूल दस्तावेज़ जांचें या स्पष्ट प्रति अपलोड करें।",
}
_CONSULTATION_NOT_DOCUMENTED = {
    "en": "You can discuss this report with your doctor, who will look at these findings alongside your symptoms, age, and overall health.",
    "kn": "ನಿಮ್ಮ ಲಕ್ಷಣಗಳು, ವಯಸ್ಸು ಮತ್ತು ಒಟ್ಟಾರೆ ಆರೋಗ್ಯದೊಂದಿಗೆ ಈ ವರದಿಯನ್ನು ಅರ್ಥೈಸಲು ದಯವಿಟ್ಟು ನಿಮ್ಮ ವೈದ್ಯರೊಂದಿಗೆ ಚರ್ಚಿಸಿ.",
    "hi": "आप इस रिपोर्ट को अपने डॉक्टर के साथ साझा कर सकते हैं, जो आपके लक्षणों, उम्र और समग्र स्वास्थ्य के साथ इनकी सही व्याख्या करेंगे।",
}

_STATUS_LABELS = {
    "en": {
        "high": "Above reference range",
        "low": "Below reference range",
        "at_lower": "At lower limit",
        "at_upper": "At upper limit",
        "within": "Within reference range",
        "unknown": "Reference range not provided",
        "uncertain": "Needs verification",
    },
    "kn": {
        "high": "ಉಲ್ಲೇಖಿತ ಮಿತಿಗಿಂತ ಹೆಚ್ಚು",
        "low": "ಉಲ್ಲೇಖಿತ ಮಿತಿಗಿಂತ ಕಡಿಮೆ",
        "at_lower": "ಕೆಳಗಿನ ಮಿತಿಯ ಅಂಚಿನಲ್ಲಿ",
        "at_upper": "ಮೇಲಿನ ಮಿತಿಯ ಅಂಚಿನಲ್ಲಿ",
        "within": "ಉಲ್ಲೇಖಿತ ಮಿತಿಯೊಳಗೆ",
        "unknown": "ಉಲ್ಲೇಖ ಮಿತಿ ನೀಡಿಲ್ಲ",
        "uncertain": "ಪರಿಶೀಲನೆ ಅಗತ್ಯ",
    },
    "hi": {
        "high": "संदर्भ सीमा से अधिक",
        "low": "संदर्भ सीमा से कम",
        "at_lower": "निचली सीमा पर",
        "at_upper": "ऊपरी सीमा पर",
        "within": "संदर्भ सीमा के भीतर",
        "unknown": "संदर्भ सीमा नहीं दी गई",
        "uncertain": "सत्यापन आवश्यक",
    },
}

_REPORT_HEADINGS = (
    "Patient Information|Chief Complaints|Presenting Complaints|Symptoms|"
    "Medical History|Clinical Examination|Physical Examination|"
    "Laboratory Investigations|Investigations|Diagnosis|Clinical Diagnosis|"
    "Assessment|Impression|Findings|Detailed Findings|Treatment and Medication|"
    "Treatment|Medication|Medications|Rx|Recommendations|Recommendation|Plan|"
    "Diet and Lifestyle Recommendations|Diet and Lifestyle|Follow-up and Prognosis|"
    "Follow-up|Follow Up|Prognosis|Conclusion|Report Date|Date of Examination|"
    "Examination Date|Exam Date|Study Date|DISCLAIMER|Testing note"
)

_SYMPTOM_EXPLAINERS: tuple[tuple[str, dict[str, tuple[str, str]]], ...] = (
    (
        "fatigue",
        {
            "en": ("Fatigue / Tiredness", "Feeling unusually tired or low on energy; noted in your report's clinical complaints."),
            "kn": ("ಆಯಾಸ / ಸುಸ್ತು", "ಸಾಮಾನ್ಯಕ್ಕಿಂತ ಹೆಚ್ಚು ಆಯಾಸ ಅಥವಾ ಶಕ್ತಿ ಕಡಿಮೆ ಅನಿಸುವುದು; ವರದಿಯ ಲಕ್ಷಣಗಳಲ್ಲಿ ಉಲ್ಲೇಖಿಸಲಾಗಿದೆ."),
            "hi": ("थकान / कमजोरी", "सामान्य से अधिक थकान या ऊर्जा की कमी महसूस होना; रिपोर्ट में इसका उल्लेख है।"),
        },
    ),
    (
        "tiredness",
        {
            "en": ("Persistent Tiredness", "Ongoing low energy or fatigue documented in the report."),
            "kn": ("ನಿರಂತರ ಆಯಾಸ", "ವರದಿಯಲ್ಲಿ ದಾಖಲಾಗಿರುವ ನಿರಂತರ ಶಕ್ತಿ ಕೊರತೆ."),
            "hi": ("लगातार थकान", "रिपोर्ट में दर्ज लगातार थकान की शिकायत।"),
        },
    ),
    (
        "weight gain",
        {
            "en": ("Unexplained Weight Gain", "Putting on weight without major diet changes, which is documented in your report."),
            "kn": ("ಅನಿರೀಕ್ಷಿತ ತೂಕ ಹೆಚ್ಚಳ", "ಆಹಾರದಲ್ಲಿ ದೊಡ್ಡ ಬದಲಾವಣೆಯಿಲ್ಲದೆ ತೂಕ ಹೆಚ್ಚಾಗುವುದು; ವರದಿಯಲ್ಲಿ ಉಲ್ಲೇಖಿಸಲಾಗಿದೆ."),
            "hi": ("अकारण वजन बढ़ना", "बिना बड़े बदलाव के वजन बढ़ना, जिसका उल्लेख आपकी रिपोर्ट में है।"),
        },
    ),
    (
        "cold",
        {
            "en": ("Sensitivity to Cold", "Feeling chilly more easily than usual, documented in the report."),
            "kn": ("ಚಳಿಗೆ ಸಂವೇದನೆ", "ಸಾಮಾನ್ಯಕ್ಕಿಂತ ಹೆಚ್ಚು ಚಳಿ ಅನಿಸುವುದು."),
            "hi": ("ठंड के प्रति संवेदनशीलता", "सामान्य से अधिक ठंड लगना।"),
        },
    ),
    (
        "dry skin",
        {
            "en": ("Dry Skin / Hair Changes", "Dryness of skin or hair changes noted in the clinical complaints."),
            "kn": ("ಒಣ ಚರ್ಮ / ಕೂದಲು ಬದಲಾವಣೆ", "ವರದಿಯಲ್ಲಿ ಉಲ್ಲೇಖಿಸಲಾದ ಒಣ ಚರ್ಮ ಅಥವಾ ಕೂದಲು ಉದುರುವಿಕೆ."),
            "hi": ("रूखी त्वचा / बालों में बदलाव", "रिपोर्ट में दर्ज रूखी त्वचा या बाल झड़ना।"),
        },
    ),
    (
        "constipation",
        {
            "en": ("Constipation", "Slower bowel movements noted in the report."),
            "kn": ("ಮಲಬದ್ಧತೆ", "ವರದಿಯಲ್ಲಿ ದಾಖಲಾಗಿರುವ ಜೀರ್ಣಕ್ರಿಯೆ ನಿಧಾನವಾಗುವ ಲಕ್ಷಣ."),
            "hi": ("कब्ज", "रिपोर्ट में दर्ज पाचन की धीमी गति।"),
        },
    ),
    (
        "difficulty concentrating",
        {
            "en": ("Difficulty Concentrating", "Trouble focusing or mental sluggishness documented in the report."),
            "kn": ("ಏಕಾಗ್ರತೆಯ ಕೊರತೆ", "ವರದಿಯಲ್ಲಿ ದಾಖಲಾಗಿರುವ ಗಮನ ಕೇಂದ್ರೀಕರಿಸಲು ತೊಂದರೆ."),
            "hi": ("ध्यान केंद्रित करने में कठिनाई", "रिपोर्ट में दर्ज एकाग्रता में कमी।"),
        },
    ),
    (
        "irregular menstrual",
        {
            "en": ("Irregular Menstrual Cycles", "Changes in menstrual cycle regularity documented in the report."),
            "kn": ("ಅನಿಯಮಿತ ಋತುಚಕ್ರ", "ವರದಿಯಲ್ಲಿ ದಾಖಲಾಗಿರುವ ಋತುಚಕ್ರದ ಬದಲಾವಣೆಗಳು."),
            "hi": ("अनियमित मासिक धर्म", "रिपोर्ट में दर्ज मासिक धर्म की अनियमितता।"),
        },
    ),
    (
        "fever",
        {
            "en": ("Fever", "Elevated body temperature documented in the report."),
            "kn": ("ಜ್ವರ", "ವರದಿಯಲ್ಲಿ ದಾಖಲಾಗಿರುವ ದೇಹದ ತಾಪಮಾನ ಹೆಚ್ಚಳ."),
            "hi": ("बुखार", "रिपोर्ट में दर्ज शरीर का बढ़ा हुआ तापमान।"),
        },
    ),
    (
        "headache",
        {
            "en": ("Headache", "Head pain or discomfort noted in the report."),
            "kn": ("ತಲೆನೋವು", "ವರದಿಯಲ್ಲಿ ಉಲ್ಲೇಖಿಸಲಾದ ತಲೆನೋವು."),
            "hi": ("सिरदर्द", "रिपोर्ट में दर्ज सिरदर्द।"),
        },
    ),
    (
        "cough",
        {
            "en": ("Cough", "Coughing symptom recorded in the report."),
            "kn": ("ಕೆಮ್ಮು", "ವರದಿಯಲ್ಲಿ ದಾಖಲಾಗಿರುವ ಕೆಮ್ಮಿನ ಲಕ್ಷಣ."),
            "hi": ("खांसी", "रिपोर्ट में दर्ज खांसी का लक्षण।"),
        },
    ),
)

_DYNAMIC_GLOSSARY: tuple[tuple[str, dict[str, tuple[str, str]]], ...] = (
    (
        "hypothyroidism",
        {
            "en": (
                "Hypothyroidism",
                "This means your thyroid gland is making less thyroid hormone than your body needs. Thyroid hormones act like your body's energy regulator, helping control metabolism, temperature, and daily energy.",
            ),
            "kn": (
                "ಹೈಪೋಥೈರಾಯ್ಡಿಸಮ್ (Hypothyroidism)",
                "ನಿಮ್ಮ ಥೈರಾಯ್ಡ್ ಗ್ರಂಥಿಯು ದೇಹಕ್ಕೆ ಬೇಕಾದಷ್ಟು ಹಾರ್ಮೋನ್ ತಯಾರಿಸುತ್ತಿಲ್ಲ ಎಂದರ್ಥ. ಈ ಹಾರ್ಮೋನುಗಳು ದೇಹದ ಶಕ್ತಿ, ಉಷ್ಣತೆ ಮತ್ತು ಚಯಾಪಚಯ ಕ್ರಿಯೆಯನ್ನು ನಿಯಂತ್ರಿಸುತ್ತವೆ.",
            ),
            "hi": (
                "हाइपोथायरायडिज्म (Hypothyroidism)",
                "इसका अर्थ है कि आपकी थायरॉइड ग्रंथि शरीर की जरूरत से कम हार्मोन बना रही है। ये हार्मोन शरीर की ऊर्जा, तापमान और मेटाबॉलिज्म को नियंत्रित करते हैं।",
            ),
        },
    ),
    (
        "hyperthyroidism",
        {
            "en": (
                "Hyperthyroidism",
                "This means the thyroid gland is producing more thyroid hormone than usual, which can speed up body processes.",
            ),
            "kn": (
                "ಹೈಪರ್‌ಥೈರಾಯ್ಡಿಸಮ್ (Hyperthyroidism)",
                "ಥೈರಾಯ್ಡ್ ಗ್ರಂಥಿಯು ಸಾಮಾನ್ಯಕ್ಕಿಂತ ಹೆಚ್ಚು ಹಾರ್ಮೋನ್ ಉತ್ಪಾದಿಸುತ್ತಿದೆ ಎಂದರ್ಥ.",
            ),
            "hi": (
                "हाइपरथायरायडिज्म (Hyperthyroidism)",
                "इसका अर्थ है कि थायरॉइड ग्रंथि सामान्य से अधिक हार्मोन बना रही है।",
            ),
        },
    ),
    (
        "levothyroxine",
        {
            "en": (
                "Levothyroxine",
                "A commonly used medicine that replaces missing thyroid hormone when the thyroid is underactive. A doctor decides the exact dose individually.",
            ),
            "kn": (
                "ಲೆವೋಥೈರಾಕ್ಸಿನ್ (Levothyroxine)",
                "ಥೈರಾಯ್ಡ್ ಹಾರ್ಮೋನ್ ಕಡಿಮೆಯಾದಾಗ ಅದನ್ನು ಸರಿದೂಗಿಸಲು ವೈದ್ಯರು ನೀಡುವ ಥೈರಾಯ್ಡ್ ಹಾರ್ಮೋನ್ ಔಷಧಿ.",
            ),
            "hi": (
                "लेवोथायरोक्सिन (Levothyroxine)",
                "एक सामान्य दवा जो कम सक्रिय थायरॉइड होने पर शरीर में थायरॉइड हार्मोन की कमी को पूरा करने के लिए डॉक्टर द्वारा दी जाती है।",
            ),
        },
    ),
    (
        "anemia",
        {
            "en": (
                "Anemia / Anaemia",
                "A condition where your blood has fewer red blood cells or less hemoglobin than usual, so less oxygen reaches your tissues.",
            ),
            "kn": (
                "ರಕ್ತಹೀನತೆ (Anemia)",
                "ರಕ್ತದಲ್ಲಿ ಹಿಮೋಗ್ಲೋಬಿನ್ ಅಥವಾ ಕೆಂಪು ರಕ್ತ ಕಣಗಳು ಸಾಮಾನ್ಯಕ್ಕಿಂತ ಕಡಿಮೆ ಇರುವ ಸ್ಥಿತಿ.",
            ),
            "hi": (
                "एनीमिया (Anemia / खून की कमी)",
                "ऐसी स्थिति जिसमें रक्त में हीमोग्लोबिन या लाल रक्त कोशिकाएं सामान्य से कम हो जाती हैं।",
            ),
        },
    ),
    (
        "anaemia",
        {
            "en": (
                "Anaemia",
                "A condition where your blood has fewer red blood cells or less hemoglobin than usual, which can make you feel tired.",
            ),
            "kn": (
                "ರಕ್ತಹೀನತೆ (Anaemia)",
                "ರಕ್ತದಲ್ಲಿ ಹಿಮೋಗ್ಲೋಬಿನ್ ಅಥವಾ ಕೆಂಪು ರಕ್ತ ಕಣಗಳು ಕಡಿಮೆಯಿರುವ ಸ್ಥಿತಿ.",
            ),
            "hi": (
                "एनीमिया (Anaemia)",
                "रक्त में हीमोग्लोबिन या लाल रक्त कोशिकाओं की कमी।",
            ),
        },
    ),
    (
        "diabetes",
        {
            "en": (
                "Diabetes",
                "A condition where blood sugar (glucose) stays higher than normal because the body needs help moving sugar into cells for energy.",
            ),
            "kn": (
                "ಮಧುಮೇಹ (Diabetes)",
                "ರಕ್ತದಲ್ಲಿನ ಸಕ್ಕರೆ (ಗ್ಲೂಕೋಸ್) ಪ್ರಮಾಣವು ಸಾಮಾನ್ಯಕ್ಕಿಂತ ಹೆಚ್ಚಾಗಿರುವ ಸ್ಥಿತಿ.",
            ),
            "hi": (
                "मधुमेह (Diabetes)",
                "ऐसी स्थिति जिसमें रक्त में शर्करा (ग्लूकोज) का स्तर सामान्य से अधिक रहता है।",
            ),
        },
    ),
    (
        "sinusitis",
        {
            "en": (
                "Sinusitis",
                "Swelling or inflammation of the air-filled spaces (sinuses) around your nose and forehead, often causing congestion or facial pressure.",
            ),
            "kn": (
                "ಸೈನುಸೈಟಿಸ್ (Sinusitis)",
                "ಮೂಗು ಮತ್ತು ಹಣೆಯ ಸುತ್ತಲಿನ ಗಾಳಿ ಕೋಣೆಗಳಲ್ಲಿ (ಸೈನಸ್) ಉಂಟಾಗುವ ಊತ.",
            ),
            "hi": (
                "साइनसाइटिस (Sinusitis)",
                "नाक और माथे के आसपास की हवा की थैलियों (साइनस) में सूजन।",
            ),
        },
    ),
    (
        "cholesterol",
        {
            "en": (
                "Cholesterol",
                "A fatty substance in the blood. Your body needs some cholesterol, while balancing 'good' (HDL) and 'bad' (LDL) cholesterol supports heart health.",
            ),
            "kn": (
                "ಕೊಲೆಸ್ಟ್ರಾಲ್ (Cholesterol)",
                "ರಕ್ತದಲ್ಲಿರುವ ಕೊಬ್ಬಿನ ಅಂಶ. ಹೃದಯದ ಆರೋಗ್ಯಕ್ಕೆ ಒಳ್ಳೆಯ (HDL) ಮತ್ತು ಕೆಟ್ಟ (LDL) ಕೊಲೆಸ್ಟ್ರಾಲ್ ಸಮತೋಲನ ಮುಖ್ಯ.",
            ),
            "hi": (
                "कोलेस्ट्रॉल (Cholesterol)",
                "रक्त में मौजूद एक वसा जैसा पदार्थ। हृदय स्वास्थ्य के लिए अच्छे (HDL) और बुरे (LDL) कोलेस्ट्रॉल का संतुलन जरूरी है।",
            ),
        },
    ),
)

_SUBTYPE_PURPOSE_EN: dict[str, str] = {
    "Thyroid Profile": "checks how well your thyroid gland is making hormones that act like your body's energy regulator",
    "Complete Blood Count (CBC)": "checks your red blood cells, oxygen-carrying hemoglobin, infection-fighting white blood cells, and clotting platelets",
    "Blood Glucose / Diabetes Panel": "checks your current blood sugar and your average blood sugar over the past few months",
    "Liver Function Test (LFT)": "checks liver enzymes and proteins to see how smoothly your liver is working",
    "Kidney Function Test (KFT / RFT)": "checks how well your kidneys are filtering waste products from your blood",
    "Lipid Profile": "checks your blood cholesterol and fats (triglycerides) to help assess heart and blood-vessel health",
    "Urine Examination": "checks a urine sample for signs of infection, hydration, or kidney filtering changes",
}


def _not_mentioned(language: str) -> str:
    return _NOT_MENTIONED.get(language, _NOT_MENTIONED["en"])


def _section_value(sections: dict[str, Any], *names: str) -> Optional[str]:
    for name in names:
        value = sections.get(name)
        if isinstance(value, str) and value.strip():
            return value.strip()
        if isinstance(value, list):
            items = [item.strip() for item in value if isinstance(item, str) and item.strip()]
            if items:
                return "\n".join(items)
    return None


def _extract_labeled_value(raw_text: str, *labels: str) -> Optional[str]:
    label_pattern = "|".join(re.escape(label) for label in labels)
    inline = re.compile(
        rf"^\s*(?:\d+[.)]\s*)?(?:{label_pattern})\s*[:\-]\s*(.+?)\s*$",
        re.IGNORECASE,
    )
    heading = re.compile(
        rf"^\s*(?:\d+[.)]\s*)?(?:{label_pattern})\s*[:\-]?\s*$",
        re.IGNORECASE,
    )
    lines = raw_text.splitlines()
    for index, line in enumerate(lines):
        match = inline.match(line)
        if match:
            cand = match.group(1).strip()
            if not contains_sample_report_marker(cand):
                return cand
            continue
        if heading.match(line):
            for candidate in lines[index + 1:]:
                candidate = candidate.strip()
                if not candidate:
                    continue
                if re.match(rf"^(?:{_REPORT_HEADINGS})\s*[:\-]?", candidate, re.IGNORECASE):
                    break
                if not contains_sample_report_marker(candidate):
                    return candidate
                break
    return None


def _extract_section(raw_text: str, *labels: str) -> Optional[str]:
    label_pattern = "|".join(re.escape(label) for label in labels)
    stop_pattern = rf"^[ \t]*(?:\d+[.)]\s*)?(?:{_REPORT_HEADINGS})[ \t]*(?:[:\-]|$)"
    pattern = re.compile(
        rf"^[ \t]*(?:\d+[.)]\s*)?(?:{label_pattern})[ \t]*"
        rf"(?:[:\-][ \t]*|[ \t]*\n+)(.+?)"
        rf"(?={stop_pattern}|\Z)",
        re.IGNORECASE | re.MULTILINE | re.DOTALL,
    )
    match = pattern.search(raw_text)
    if not match:
        return None
    text = re.sub(r"[ \t]+\n", "\n", match.group(1)).strip()
    return text or None


def _parse_numeric_and_bounds(value_str: str, range_text: str) -> tuple[Optional[float], Optional[float], Optional[float]]:
    try:
        val = float(value_str)
    except (TypeError, ValueError):
        return None, None, None
    if not range_text:
        return val, None, None
    m = re.search(r"(\d+(?:\.\d+)?)\s*(?:[-–—]|to)\s*(\d+(?:\.\d+)?)", range_text, re.IGNORECASE)
    if m:
        lo, hi = float(m.group(1)), float(m.group(2))
        return val, min(lo, hi), max(lo, hi)
    m_lt = re.search(r"<\s*(\d+(?:\.\d+)?)", range_text)
    if m_lt:
        return val, None, float(m_lt.group(1))
    m_gt = re.search(r">\s*(\d+(?:\.\d+)?)", range_text)
    if m_gt:
        return val, float(m_gt.group(1)), None
    return val, None, None


def _status_key(result: dict[str, Any]) -> str:
    value_str = str(result.get("recorded_value_text") or "").strip()
    is_numeric = bool(re.match(r"^[+-]?\d+(?:\.\d+)?$", value_str))
    if result.get("is_uncertain_ocr") and not is_numeric:
        return "uncertain"
    if result.get("is_uncertain_ocr") and result.get("patient_confirmed") is False:
        return "uncertain"

    base_status = {
        "above_reference_range": "high",
        "below_reference_range": "low",
        "within_reference_range": "within",
    }.get(str(result.get("range_status")), "unknown")

    if base_status == "within":
        val, lo, hi = _parse_numeric_and_bounds(value_str, str(result.get("printed_reference_range") or ""))
        if val is not None:
            if lo is not None and abs(val - lo) < 1e-6:
                return "at_lower"
            if hi is not None and abs(val - hi) < 1e-6:
                return "at_upper"
    return base_status


def _friendly_pattern_insight(
    *,
    lang: str,
    result_rows: list[dict[str, str]],
    diagnosis: Optional[str],
) -> str:
    by_name = {r["test_name"].lower(): r for r in result_rows}
    tsh = by_name.get("tsh")
    ft4 = by_name.get("free t4")
    hba1c = by_name.get("hba1c")
    glucose = by_name.get("fasting blood glucose")
    hb = by_name.get("hemoglobin")
    creat = by_name.get("serum creatinine")
    alt = by_name.get("alt (sgpt)")
    ast = by_name.get("ast (sgot)")

    if tsh and tsh["status_key"] == "high" and ft4 and ft4["status_key"] == "low":
        if lang == "kn":
            return (
                "ಸರಳವಾಗಿ ಹೇಳುವುದಾದರೆ, ಹೆಚ್ಚಿನ TSH (ಮೆದುಳಿನಿಂದ ಬರುವ ಬಲವಾದ ಸಂಕೇತ) ಮತ್ತು ಕಡಿಮೆ Free T4 (ಸಕ್ರಿಯ ಥೈರಾಯ್ಡ್ ಹಾರ್ಮೋನ್) "
                "ಒಟ್ಟಾಗಿ ಥೈರಾಯ್ಡ್ ಗ್ರಂಥಿ ನಿಧಾನವಾಗಿ ಕೆಲಸ ಮಾಡುತ್ತಿದೆ ಎಂಬುದನ್ನು ತೋರಿಸುತ್ತವೆ."
            )
        if lang == "hi":
            return (
                "सरल शब्दों में, बढ़ा हुआ TSH (मस्तिष्क से भेजा गया मजबूत संकेत) और कम Free T4 (उपलब्ध सक्रिय हार्मोन) "
                "मिलकर यह दिखाते हैं कि थायरॉइड ग्रंथि थोड़ा धीमे काम कर रही है।"
            )
        return (
            "In simple words, when TSH is higher than normal while Free T4 is lower than normal, it means your brain is sending "
            "a stronger signal asking your thyroid to make more hormone because the active hormone level in your blood is low."
        )

    if (hba1c and hba1c["status_key"] == "high") or (glucose and glucose["status_key"] == "high"):
        if lang == "kn":
            return "ಸಕ್ಕರೆ ಮಟ್ಟವು ಸಾಮಾನ್ಯ ಮಿತಿಗಿಂತ ಹೆಚ್ಚಿರುವುದರಿಂದ ಆಹಾರ, ವ್ಯಾಯಾಮ ಮತ್ತು ವೈದ್ಯಕೀಯ ಮಾರ್ಗದರ್ಶನದ ಕುರಿತು ವೈದ್ಯರೊಂದಿಗೆ ಚರ್ಚಿಸುವುದು ಉಪಯುಕ್ತ."
        if lang == "hi":
            return "रक्त शर्करा का स्तर सामान्य सीमा से अधिक होने के कारण अपने डॉक्टर से आहार, दिनचर्या और जांच के बारे में चर्चा करना उपयोगी रहेगा।"
        return "In simple words, your report shows higher-than-usual blood sugar levels, which is worth reviewing calmly with your doctor so you can plan the right next steps."

    if hb and hb["status_key"] == "low":
        if lang == "kn":
            return "ಹಿಮೋಗ್ಲೋಬಿನ್ ಕಡಿಮೆಯಿರುವುದು ರಕ್ತದ ಆಮ್ಲಜನಕ ಸಾಗಿಸುವ ಸಾಮರ್ಥ್ಯ ಕಡಿಮೆಯಾಗಿದೆ ಎಂಬುದನ್ನು ಸೂಚಿಸುತ್ತದೆ; ಇದರ ಕಾರಣವನ್ನು ವೈದ್ಯರು ಪರಿಶೀಲಿಸುತ್ತಾರೆ."
        if lang == "hi":
            return "कम हीमोग्लोबिन यह दर्शाता है कि रक्त में ऑक्सीजन ले जाने वाला प्रोटीन सामान्य से कम है, जिसकी वजह डॉक्टर जांचकर बता सकते हैं।"
        return "In simple words, a lower hemoglobin level means your blood is carrying slightly less oxygen than usual, which can often explain tiredness and is easy for a doctor to evaluate."

    if (alt and alt["status_key"] == "high") or (ast and ast["status_key"] == "high"):
        if lang == "en":
            return "In simple words, elevated liver enzyme readings are a signal for your doctor to check for temporary liver irritation, medicines, or lifestyle factors."

    if creat and creat["status_key"] == "high":
        if lang == "en":
            return "In simple words, a higher creatinine reading suggests your doctor may want to review how smoothly your kidneys are filtering, along with hydration and other health factors."

    if diagnosis:
        if lang == "kn":
            return f"ಈ ಫಲಿತಾಂಶಗಳನ್ನು ವರದಿಯಲ್ಲಿ ದಾಖಲಾಗಿರುವ '{diagnosis}' ಹಿನ್ನೆಲೆಯಲ್ಲಿ ಅರ್ಥಮಾಡಿಕೊಳ್ಳಬೇಕು."
        if lang == "hi":
            return f"इन परिणामों को रिपोर्ट में दर्ज '{diagnosis}' के संदर्भ में समझना चाहिए।"
        return f"These findings fit best when viewed together with the '{diagnosis}' context noted in your report."
    return ""


def _build_friendly_result_explanation(row_input: dict[str, Any], status_key: str, lang: str) -> str:
    test_name = str(row_input.get("standard_name") or row_input.get("english_name") or "").strip()
    val = str(row_input.get("recorded_value_text") or "").strip()
    unit = str(row_input.get("recorded_unit") or "").strip()
    ref_range = str(row_input.get("printed_reference_range") or "").strip()
    val_disp = f"{val} {unit}".strip()

    if status_key == "uncertain":
        return _UNCERTAIN_VALUE_MSG[lang]

    what_it_measures = str(row_input.get("what_it_measures") or "").strip()
    if lang == "en":
        if status_key == "high":
            status_phrase = (
                f"Your result is {val_disp}, which is above the lab's printed range of {ref_range}."
                if ref_range
                else f"Your result is {val_disp}, which is above the lab's printed range."
            )
            why = str(row_input.get("general_significance") or "").strip()
        elif status_key == "low":
            status_phrase = (
                f"Your result is {val_disp}, which is below the lab's printed range of {ref_range}."
                if ref_range
                else f"Your result is {val_disp}, which is below the lab's printed range."
            )
            why = str(row_input.get("general_significance") or "").strip()
        elif status_key == "at_lower":
            status_phrase = f"Your result is {val_disp}, sitting right at the lower edge of the printed range ({ref_range})."
            why = "This is borderline, so your doctor will look at it alongside your other results."
        elif status_key == "at_upper":
            status_phrase = f"Your result is {val_disp}, sitting right at the upper edge of the printed range ({ref_range})."
            why = "This is borderline, so your doctor will look at it alongside your other results."
        elif status_key == "within":
            status_phrase = (
                f"Your result is {val_disp}, which is comfortably within the lab's printed range ({ref_range})."
                if ref_range
                else f"Your result is {val_disp}, which is within the lab's printed range."
            )
            why = "Even when a single test is normal, doctors always read all tests together."
        else:
            status_phrase = f"Your report records {test_name} as {val_disp} (no reference range was printed)."
            why = "Your doctor can tell you what target range fits you best."
        return " ".join(p for p in (what_it_measures, status_phrase, why) if p)

    # Kannada / Hindi reuse localized KB strings naturally
    parts = [
        what_it_measures,
        str(row_input.get("range_status_explanation") or "").strip(),
        str(row_input.get("general_significance") if status_key in {"high", "low"} else "").strip(),
    ]
    return " ".join(p for p in parts if p)


def _build_lab_narrative_summary(
    *,
    lang: str,
    subtype_label: str,
    diagnosis: Optional[str],
    result_rows: list[dict[str, str]],
    report_date: Optional[str],
) -> str:
    abnormal = [r for r in result_rows if r["status_key"] in {"high", "low"}]
    borderline = [r for r in result_rows if r["status_key"] in {"at_lower", "at_upper"}]
    within = [r for r in result_rows if r["status_key"] == "within"]
    uncertain = [r for r in result_rows if r["status_key"] == "uncertain"]
    pattern_note = _friendly_pattern_insight(lang=lang, result_rows=result_rows, diagnosis=diagnosis)

    if lang == "kn":
        parts = [f"ನಿಮ್ಮ {subtype_label} ವರದಿಯನ್ನು ಸರಳವಾಗಿ ನೋಡೋಣ" + (f" (ದಿನಾಂಕ: {report_date})." if report_date else ".")]
        if diagnosis:
            parts.append(f"ನಿಮ್ಮ ವರದಿಯಲ್ಲಿ '{diagnosis}' ಎಂದು ದಾಖಲಾಗಿದೆ.")
        if abnormal:
            parts.append("ಸಾಮಾನ್ಯ ಮಿತಿಯ ಹೊರಗಿರುವ ಮುಖ್ಯ ಫಲಿತಾಂಶಗಳು: " + ", ".join(f"{r['test_name']} ({r['value']} — {r['status']})" for r in abnormal) + ".")
        if borderline:
            parts.append("ಮಿತಿಯ ಅಂಚಿನಲ್ಲಿರುವ ಫಲಿತಾಂಶಗಳು: " + ", ".join(f"{r['test_name']} ({r['value']})" for r in borderline) + ".")
        if within:
            parts.append("ಸಾಮಾನ್ಯ ಮಿತಿಯೊಳಗಿರುವ ಫಲಿತಾಂಶಗಳು: " + ", ".join(f"{r['test_name']} ({r['value']})" for r in within) + ".")
        if pattern_note:
            parts.append(pattern_note)
        if uncertain:
            parts.append(f"{len(uncertain)} ಫಲಿತಾಂಶವನ್ನು ಸ್ಪಷ್ಟವಾಗಿ ಓದಲು ಸಾಧ್ಯವಾಗಲಿಲ್ಲ; ದಯವಿಟ್ಟು ಮೂಲ ವರದಿಯೊಂದಿಗೆ ಪರಿಶೀಲಿಸಿ.")
        return " ".join(parts)

    if lang == "hi":
        parts = [f"आइए आपकी {subtype_label} रिपोर्ट को आसान भाषा में समझें" + (f" (दिनांक: {report_date})।" if report_date else "।")]
        if diagnosis:
            parts.append(f"आपकी रिपोर्ट में '{diagnosis}' दर्ज किया गया है।")
        if abnormal:
            parts.append("सीमा से बाहर के मुख्य परिणाम: " + ", ".join(f"{r['test_name']} ({r['value']} — {r['status']})" for r in abnormal) + "।")
        if borderline:
            parts.append("सीमा के किनारे पर मान: " + ", ".join(f"{r['test_name']} ({r['value']})" for r in borderline) + "।")
        if within:
            parts.append("सामान्य सीमा के भीतर परिणाम: " + ", ".join(f"{r['test_name']} ({r['value']})" for r in within) + "।")
        if pattern_note:
            parts.append(pattern_note)
        if uncertain:
            parts.append(f"{len(uncertain)} परिणाम स्पष्ट रूप से पढ़ा नहीं जा सका; कृपया मूल रिपोर्ट से मिलान करें।")
        return " ".join(parts)

    # English warm, human-like healthcare educator narrative
    purpose = _SUBTYPE_PURPOSE_EN.get(subtype_label)
    date_phrase = f" from {report_date}" if report_date else ""
    parts = [f"Let's understand your {subtype_label} report{date_phrase}."]
    if diagnosis:
        intro = f"Your report describes {diagnosis}."
        if purpose:
            intro += f" This test {purpose}."
        parts.append(intro)
    elif purpose:
        parts.append(f"This test {purpose}.")

    if abnormal:
        ab_phrases = [f"{r['test_name']} ({r['value']}, {r['status'].lower()})" for r in abnormal]
        parts.append("Here is what stands out: " + ", and ".join(ab_phrases) + ".")
    if borderline:
        bd_phrases = [f"{r['test_name']} ({r['value']}, {r['status'].lower()})" for r in borderline]
        parts.append("At the boundary of the reference range: " + ", ".join(bd_phrases) + ".")
    if within:
        in_phrases = [f"{r['test_name']} ({r['value']})" for r in within]
        parts.append("Within the lab's printed range: " + ", ".join(in_phrases) + ".")
    if pattern_note:
        parts.append(pattern_note)
    if uncertain:
        parts.append(
            f"One or more entries ({len(uncertain)}) could not be read clearly from the uploaded copy, so please check those specific numbers on your original paper report."
        )
    if not abnormal and not borderline and within:
        parts.append("Overall, every readable measurement with a printed range sits within the lab's normal limits.")
    return " ".join(parts)


def build_seven_section_report_summary(
    *,
    raw_text: str,
    category: str,
    subtype_label: str,
    language: str,
    lab_results: list[dict[str, Any]],
    structured_document: Optional[dict[str, Any]] = None,
    radiology_summary: Optional[dict[str, Any]] = None,
    report_date: Optional[str] = None,
    possible_general_significance: Optional[list[str]] = None,
    suggested_next_steps: Optional[list[str]] = None,
    doctor_consultation_guidance: Optional[str] = None,
    urgent_care_notice: Optional[str] = None,
) -> dict[str, Any]:
    """Build friendly, report-specific patient explanations from extracted report text and structured results."""
    lang = language if language in _SECTION_TITLES else "en"
    missing = _not_mentioned(lang)
    titles = _SECTION_TITLES[lang]
    statuses = _STATUS_LABELS[lang]
    sections = (
        structured_document.get("sections", {})
        if isinstance(structured_document, dict)
        and isinstance(structured_document.get("sections"), dict)
        else {}
    )

    diagnosis = (
        _section_value(
            sections,
            "diagnosis_as_documented",
            "documented_diagnosis",
            "clinical_diagnosis",
            "final_diagnosis",
            "diagnosis",
        )
        or _extract_labeled_value(
            raw_text,
            "Final Diagnosis",
            "Primary Diagnosis",
            "Clinical Diagnosis",
            "Diagnosis",
        )
    )
    if diagnosis and contains_sample_report_marker(diagnosis):
        diagnosis = None

    symptoms_findings = (
        _section_value(sections, "chief_complaints", "presenting_complaints", "symptoms")
        or _extract_section(raw_text, "Chief Complaints", "Presenting Complaints", "Symptoms")
    )
    findings = (
        _section_value(
            sections,
            "findings",
            "detailed_findings",
            "clinical_examination",
            "physical_examination",
            "clinical_indication",
            "medications",
            "procedure_or_hospital_course",
        )
        or _extract_section(
            raw_text,
            "Findings",
            "Detailed Findings",
            "Clinical Examination",
            "Physical Examination",
            "Clinical Indication",
            "Medications",
        )
    )
    impression = (
        _section_value(sections, "impression", "conclusion")
        or _extract_section(raw_text, "Impression", "Conclusion")
    )
    treatment = (
        _section_value(sections, "treatment_and_medication", "treatment", "medication", "medications")
        or _extract_section(raw_text, "Treatment and Medication", "Treatment", "Medication", "Medications", "Rx")
    )
    lifestyle = (
        _section_value(sections, "diet_and_lifestyle", "lifestyle_recommendations")
        or _extract_section(raw_text, "Diet and Lifestyle Recommendations", "Diet and Lifestyle")
    )
    recommendations = (
        _section_value(sections, "recommendations", "recommendation", "plan")
        or _extract_section(raw_text, "Recommendations", "Recommendation", "Plan")
    )
    followup = (
        _section_value(sections, "follow_up_instructions", "follow_up", "followup")
        or _extract_section(raw_text, "Follow-up and Prognosis", "Follow-up", "Follow Up", "Prognosis")
    )

    observations: list[str] = []
    glossary: list[dict[str, str]] = []
    if radiology_summary:
        clinical_indication = radiology_summary.get("clinical_indication")
        if clinical_indication:
            symptoms_findings = clinical_indication
        findings = radiology_summary.get("findings_simple") or findings
        impression = radiology_summary.get("impression_simple") or impression
        recommendations = radiology_summary.get("recommendations") or recommendations
        followup = (
            radiology_summary.get("follow_up_instruction")
            or radiology_summary.get("follow_up_date")
            or followup
        )
        observations = [
            item for item in radiology_summary.get("important_observations", [])
            if isinstance(item, str) and item.strip()
        ]
        glossary = [
            item for item in radiology_summary.get("terminology_glossary", [])
            if isinstance(item, dict)
            and isinstance(item.get("term"), str)
            and isinstance(item.get("plain_meaning"), str)
        ]

    # Dynamic glossary from terms actually appearing in this report
    seen_glossary_terms: set[str] = {g["term"].lower() for g in glossary}
    raw_lower = (raw_text or "").lower()
    for kw, translations in _DYNAMIC_GLOSSARY:
        if re.search(rf"\b{re.escape(kw)}\b", raw_lower):
            term_label, term_meaning = translations.get(lang, translations["en"])
            if term_label.lower() not in seen_glossary_terms:
                glossary.append({"term": term_label, "plain_meaning": term_meaning})
                seen_glossary_terms.add(term_label.lower())

    # Extract symptom items from clinical text when present
    symptom_items: list[dict[str, str]] = []
    symptom_source = f"{symptoms_findings or ''}\n{findings or ''}".lower()
    for kw, translations in _SYMPTOM_EXPLAINERS:
        if kw in symptom_source:
            label, desc = translations.get(lang, translations["en"])
            symptom_items.append({"symptom": label, "explanation": desc})

    result_rows: list[dict[str, str]] = []
    lab_observations: list[str] = []

    for result in lab_results:
        value = str(result.get("recorded_value_text") or "").strip()
        if not value:
            continue
        test_name = str(result.get("standard_name") or result.get("english_name") or "").strip()
        unit = str(result.get("recorded_unit") or "").strip()
        range_text = str(result.get("printed_reference_range") or "").strip()
        status_key = _status_key(result)

        display_val = (
            _UNCERTAIN_VALUE_MSG[lang]
            if (status_key == "uncertain" and not re.match(r"^[+-]?\d+(?:\.\d+)?$", value))
            else f"{value}{f' {unit}' if unit else ''}"
        )
        explanation = _build_friendly_result_explanation(result, status_key, lang)

        result_rows.append(
            {
                "test_name": test_name,
                "value": display_val,
                "unit": unit,
                "reference_range": range_text or _RANGE_NOT_PROVIDED[lang],
                "status": statuses[status_key],
                "status_key": status_key,
                "explanation": explanation or missing,
            }
        )

        # Populate terminology glossary from curated KB for tests in this report
        if test_name and test_name.lower() not in seen_glossary_terms:
            kb_entry = get_kb_parameter(test_name)
            if kb_entry and lang in kb_entry.get("translations", {}):
                tr = kb_entry["translations"][lang]
                glossary.append({
                    "term": tr.get("localized_name") or test_name,
                    "plain_meaning": tr.get("what_it_measures") or "",
                })
                seen_glossary_terms.add(test_name.lower())

        if status_key in {"high", "low", "at_lower", "at_upper"}:
            lab_observations.append(
                f"{test_name}: {display_val} ({statuses[status_key]}). "
                + (str(result.get("general_significance") or "").strip())
            )

    report_date = report_date or _extract_labeled_value(
        raw_text,
        "Date of Examination",
        "Examination Date",
        "Exam Date",
        "Report Date",
        "Study Date",
        "Collection Date",
    )

    if category == "radiology" and radiology_summary:
        overview = radiology_summary.get("overview") or findings or impression or missing
    elif result_rows:
        overview = _build_lab_narrative_summary(
            lang=lang,
            subtype_label=subtype_label,
            diagnosis=diagnosis,
            result_rows=result_rows,
            report_date=report_date,
        )
    else:
        non_lab_parts = []
        if lang == "kn":
            if diagnosis:
                non_lab_parts.append(f"ನಿಮ್ಮ {subtype_label} ವರದಿಯಲ್ಲಿ '{diagnosis}' ಎಂದು ದಾಖಲಾಗಿದೆ.")
            else:
                non_lab_parts.append(f"ನಿಮ್ಮ {subtype_label} ವರದಿಯು ನಿಮ್ಮ ದಾಖಲಾದ ವೈದ್ಯಕೀಯ ಅಂಶಗಳನ್ನು ಸರಳವಾಗಿ ವಿವರಿಸುತ್ತದೆ.")
        elif lang == "hi":
            if diagnosis:
                non_lab_parts.append(f"आपकी {subtype_label} रिपोर्ट में '{diagnosis}' दर्ज किया गया है।")
            else:
                non_lab_parts.append(f"आपकी {subtype_label} रिपोर्ट आपके दर्ज किए गए चिकित्सीय निष्कर्षों को सरल भाषा में बताती है।")
        else:
            if diagnosis:
                non_lab_parts.append(f"Let's understand your {subtype_label} report. It documents {diagnosis}.")
            else:
                non_lab_parts.append(f"Let's understand your {subtype_label} report. It outlines your recorded clinical findings.")
        if impression:
            non_lab_parts.append(impression)
        elif findings:
            non_lab_parts.append(findings)
        overview = " ".join(non_lab_parts)

    explicit_date = None
    if followup:
        date_match = re.search(
            r"\b(\d{1,2}(?:st|nd|rd|th)?\s+[A-Za-z]{3,9},?\s+\d{4}|"
            r"\d{1,2}[/-]\d{1,2}[/-]\d{4})\b",
            followup,
            re.IGNORECASE,
        )
        explicit_date = date_match.group(1) if date_match else None
    appointment_confirmed = bool(
        explicit_date and re.search(r"\b(?:appointment|scheduled|booked)\b", followup or "", re.IGNORECASE)
    )

    heading = subtype_label + (f" — {report_date}" if report_date else "")

    implications = [
        item.strip()
        for item in (possible_general_significance or [])
        if isinstance(item, str) and item.strip()
    ]
    implication_note = " ".join(implications) if implications else ""

    treatment_clean = treatment or ""
    lifestyle_clean = lifestyle or ""
    recommendations_clean = recommendations or ""
    if not (treatment_clean or lifestyle_clean or recommendations_clean):
        treatment_note = _NO_TREATMENT_DOCUMENTED[lang]
    else:
        treatment_note = {
            "en": "Above are instructions written directly in your uploaded report. General reminder: never start, stop, or adjust any medicine without checking with your doctor.",
            "kn": "ಮೇಲೆ ತೋರಿಸಿರುವುದು ನಿಮ್ಮ ವರದಿಯಲ್ಲಿ ಬರೆದಿರುವ ಸೂಚನೆಗಳು ಮಾತ್ರ. ಸಾಮಾನ್ಯ ಸಲಹೆ: ವೈದ್ಯರ ಸಲಹೆಯಿಲ್ಲದೆ ಯಾವುದೇ ಔಷಧಿಯನ್ನು ಪ್ರಾರಂಭಿಸಬೇಡಿ ಅಥವಾ ಬದಲಾಯಿಸಬೇಡಿ.",
            "hi": "ऊपर केवल आपकी अपलोड की गई रिपोर्ट में लिखे निर्देश दिए गए हैं। सामान्य सलाह: अपने डॉक्टर से पूछे बिना कोई दवा शुरू, बंद या बदलें नहीं।",
        }[lang]
    if implication_note:
        treatment_note = f"{implication_note} {treatment_note}".strip()

    followup_items = [item.strip() for item in (followup,) if isinstance(item, str) and item.strip()]
    reported_followup = " ".join(followup_items) if followup_items else _NO_FOLLOWUP_DOCUMENTED[lang]

    consultation_parts: list[str] = []
    if urgent_care_notice:
        consultation_parts.append(urgent_care_notice)
    if doctor_consultation_guidance:
        consultation_parts.append(doctor_consultation_guidance)
    else:
        consultation_parts.append(_CONSULTATION_NOT_DOCUMENTED[lang])
    disclaimer_short = get_kb_disclaimer(lang)
    if disclaimer_short not in consultation_parts:
        consultation_parts.append(disclaimer_short)
    conclusion_text = " ".join(consultation_parts)

    # Simple 2-3 sentence takeaway
    pattern_note = _friendly_pattern_insight(lang=lang, result_rows=result_rows, diagnosis=diagnosis)
    if lang == "kn":
        simple_takeaway = (
            (pattern_note + " " if pattern_note else "")
            + "ಈ ವರದಿಯನ್ನು ನಿಮ್ಮ ವೈದ್ಯರೊಂದಿಗೆ ಹಂಚಿಕೊಳ್ಳಿ; ಅವರು ನಿಮ್ಮ ಲಕ್ಷಣಗಳನ್ನು ಪರಿಶೀಲಿಸಿ ಮುಂದಿನ ಸೂಕ್ತ ಸಲಹೆ ನೀಡುತ್ತಾರೆ."
        )
    elif lang == "hi":
        simple_takeaway = (
            (pattern_note + " " if pattern_note else "")
            + "इस रिपोर्ट को अपने डॉक्टर के साथ साझा करें, ताकि वे आपके लक्षणों के साथ सही सलाह दे सकें।"
        )
    else:
        if result_rows and any(r["status_key"] in {"high", "low"} for r in result_rows):
            simple_takeaway = (
                (pattern_note + " " if pattern_note else "")
                + "You can share this report with your doctor so they can review these readings alongside how you feel and guide your next steps."
            )
        elif category == "radiology" and impression:
            simple_takeaway = f"In short, the main takeaway from your {subtype_label} is: {impression} Discuss these findings with your doctor to plan any next steps."
        else:
            simple_takeaway = f"In short, this {subtype_label} report summarizes your recorded results. Review it with your doctor so they can interpret it in the context of your health."

    return {
        "report_heading": heading,
        "report_date": report_date,
        "is_laboratory": category == "laboratory",
        "section_titles": titles,
        "section_1_summary": overview,
        "section_2_symptoms_findings": {
            "summary": symptoms_findings or (findings if not result_rows else "") or "",
            "items": symptom_items,
        },
        "section_3_lab_results": result_rows,
        "section_3_not_mentioned": "" if result_rows else missing,
        "section_4_written_findings": {
            "findings_simple": findings or "",
            "impression_simple": impression or "",
            "important_observations": observations + lab_observations,
            "terminology_glossary": glossary,
        },
        "section_5_treatment_recommendations": {
            "treatment": treatment_clean,
            "lifestyle": lifestyle_clean,
            "recommendations": recommendations_clean,
            "note": treatment_note,
        },
        "section_6_followup": {
            "instruction": reported_followup,
            "explicit_date": explicit_date,
            "is_confirmed_appointment": appointment_confirmed,
        },
        "section_7_conclusion": conclusion_text,
        "simple_takeaway": simple_takeaway,
    }
