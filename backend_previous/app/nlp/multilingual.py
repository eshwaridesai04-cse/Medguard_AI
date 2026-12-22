from typing import Any
from app.models.report import ExtractedParameter, MedicalReport

SUPPORTED_LANGUAGES = ("en", "kn", "hi")

# Patient-friendly glossary and calm explanations in English, Kannada (ಕನ್ನಡ), and Hindi (हिन्दी)
PARAMETER_EXPLANATIONS: dict[str, dict[str, dict[str, str]]] = {
    "HEMOGLOBIN": {
        "en": {
            "name": "Hemoglobin",
            "what_it_is": "A protein in red blood cells that carries oxygen throughout your body.",
            "low": "A lower value can happen due to mild iron deficiency, nutrition gaps, or recent blood loss. Many causes are easily treatable—a doctor can advise simple tests or diet adjustments.",
            "high": "A slightly higher value can occur from mild dehydration or high altitude. Staying hydrated and reviewing it with a doctor helps clarify.",
            "normal": "Your oxygen-carrying red blood cell protein level is within the printed reference range.",
        },
        "kn": {
            "name": "ಹಿಮೋಗ್ಲೋಬಿನ್ (Hemoglobin)",
            "what_it_is": "ದೇಹದ ಎಲ್ಲಾ ಭಾಗಗಳಿಗೆ ಆಮ್ಲಜನಕವನ್ನು ಸಾಗಿಸುವ ಕೆಂಪು ರಕ್ತ ಕಣಗಳಲ್ಲಿನ ಪ್ರೋಟೀನ್.",
            "low": "ಮೌಲ್ಯ ಕಡಿಮೆಯಿದ್ದರೆ ಕಬ್ಬಿಣಾಂಶದ ಕೊರತೆ ಅಥವಾ ಆಹಾರದ ಕೊರತೆ ಇರಬಹುದು. ಇದು ಸಾಮಾನ್ಯವಾಗಿ ಸುಲಭವಾಗಿ ಸರಿಪಡಿಸಬಹುದಾದ ಸ್ಥಿತಿ—ವೈದ್ಯರ ಸಲಹೆ ಪಡೆಯಿರಿ.",
            "high": "ಮೌಲ್ಯ ಸ್ವಲ್ಪ ಹೆಚ್ಚಿದ್ದರೆ ದೇಹದಲ್ಲಿ ನೀರಿನ ಕೊರತೆ (dehydration) ಕಾರಣವಾಗಿರಬಹುದು. ವೈದ್ಯರೊಂದಿಗೆ ಪರಿಶೀಲಿಸಿ.",
            "normal": "ನಿಮ್ಮ ಹಿಮೋಗ್ಲೋಬಿನ್ ಮಟ್ಟವು ಸಾಮಾನ್ಯ ವ್ಯಾಪ್ತಿಯಲ್ಲಿದೆ.",
        },
        "hi": {
            "name": "हीमोग्लोबिन (Hemoglobin)",
            "what_it_is": "लाल रक्त कोशिकाओं में मौजूद एक प्रोटीन जो पूरे शरीर में ऑक्सीजन पहुंचाता है।",
            "low": "कम मान आयरन या पोषण की कमी से हो सकता है। घबराएं नहीं, डॉक्टर की सलाह से इसे आसानी से संभाला जा सकता है।",
            "high": "थोड़ा अधिक मान पानी की कमी (डिहाइड्रेशन) के कारण हो सकता है। डॉक्टर से जांच कराना उपयोगी रहेगा।",
            "normal": "आपका हीमोग्लोबिन स्तर सामान्य संदर्भ सीमा के भीतर है।",
        },
    },
    "WBC": {
        "en": {
            "name": "White Blood Cell Count (WBC)",
            "what_it_is": "Immune cells that help your body fight infections.",
            "low": "A lower count may temporarily follow a viral illness or certain medicines. Discuss with your doctor to decide if a repeat check is helpful.",
            "high": "A higher count often reflects your body responding to a mild infection, stress, or inflammation—it does not automatically indicate a serious illness.",
            "normal": "Your immune cell count is within the printed reference range.",
        },
        "kn": {
            "name": "ಬಿಳಿ ರಕ್ತ ಕಣಗಳ ಸಂಖ್ಯೆ (WBC)",
            "what_it_is": "ಸೋಂಕುಗಳ ವಿರುದ್ಧ ಹೋರಾಡುವ ರೋಗನಿರೋಧಕ ಕಣಗಳು.",
            "low": "ಕಡಿಮೆ ಸಂಖ್ಯೆಯು ವೈರಲ್ ಜ್ವರದ ನಂತರ ಅಥವಾ ಕೆಲವು ಔಷಧಿಗಳಿಂದ ತಾತ್ಕಾಲಿಕವಾಗಿ ಕಾಣಿಸಿಕೊಳ್ಳಬಹುದು. ವೈದ್ಯರನ್ನು ಸಂಪರ್ಕಿಸಿ.",
            "high": "ಹೆಚ್ಚಿನ ಸಂಖ್ಯೆಯು ಸಾಮಾನ್ಯವಾಗಿ ಸಣ್ಣ ಸೋಂಕು ಅಥವಾ ಉರಿಯೂತಕ್ಕೆ ದೇಹದ ಪ್ರತಿಕ್ರಿಯೆಯಾಗಿರುತ್ತದೆ—ಇದು ತಕ್ಷಣ ಗಂಭೀರ ರೋಗ ಎಂದರ್ಥವಲ್ಲ. ವೈದ್ಯರ ಸಲಹೆ ಪಡೆಯಿರಿ.",
            "normal": "ನಿಮ್ಮ ಬಿಳಿ ರಕ್ತ ಕಣಗಳ ಸಂಖ್ಯೆ ಸಾಮಾನ್ಯ ವ್ಯಾಪ್ತಿಯಲ್ಲಿದೆ.",
        },
        "hi": {
            "name": "श्वेत रक्त कोशिकाएं (WBC)",
            "what_it_is": "रोग प्रतिरोधक कोशिकाएं जो संक्रमण से लड़ने में मदद करती हैं।",
            "low": "कम संख्या वायरल संक्रमण के बाद या कुछ दवाओं से अस्थायी रूप से हो सकती है। डॉक्टर से सलाह लें।",
            "high": "बढ़ी हुई संख्या अक्सर सामान्य संक्रमण या सूजन के प्रति शरीर की प्रतिक्रिया होती है—यह अपने आप किसी गंभीर बीमारी का संकेत नहीं है।",
            "normal": "आपकी श्वेत रक्त कोशिकाओं की संख्या सामान्य सीमा में है।",
        },
    },
    "GLUCOSE_FASTING": {
        "en": {
            "name": "Fasting Blood Glucose",
            "what_it_is": "The amount of sugar in your blood after not eating for 8–12 hours.",
            "low": "A low fasting reading can occur if you fasted longer than usual or exercised heavily. If you feel dizzy, check with a doctor.",
            "high": "An elevated fasting reading can be influenced by recent stress, poor sleep, or blood sugar regulation changes. A single test does not diagnose diabetes—your doctor may suggest an HbA1c or repeat test.",
            "normal": "Your fasting blood sugar is within the printed reference range.",
        },
        "kn": {
            "name": "ಉಪವಾಸದ ರಕ್ತದ ಸಕ್ಕರೆ (Fasting Glucose)",
            "what_it_is": "8–12 ಗಂಟೆಗಳ ಉಪವಾಸದ ನಂತರ ರಕ್ತದಲ್ಲಿರುವ ಸಕ್ಕರೆಯ ಪ್ರಮಾಣ.",
            "low": "ಹೆಚ್ಚು ಹೊತ್ತು ಉಪವಾಸ ಮಾಡಿದರೆ ಮೌಲ್ಯ ಕಡಿಮೆಯಾಗಬಹುದು. ತಲೆಸುತ್ತು ಕಂಡರೆ ವೈದ್ಯರನ್ನು ಭೇಟಿ ಮಾಡಿ.",
            "high": "ಹೆಚ್ಚಿನ ಮೌಲ್ಯವು ಒತ್ತಡ, ನಿದ್ರಾಹೀನತೆ ಅಥವಾ ಸಕ್ಕರೆ ನಿಯಂತ್ರಣದ ಬದಲಾವಣೆಯಿಂದ ಆಗಿರಬಹುದು. ಒಂದೇ ಪರೀಕ್ಷೆಯಿಂದ ಮಧುಮೇಹ ನಿರ್ಧರಿಸಲಾಗದು—ವೈದ್ಯರನ್ನು ಸಂಪರ್ಕಿಸಿ.",
            "normal": "ನಿಮ್ಮ ಉಪವಾಸದ ರಕ್ತದ ಸಕ್ಕರೆ ಪ್ರಮಾಣ ಸಾಮಾನ್ಯ ವ್ಯಾಪ್ತಿಯಲ್ಲಿದೆ.",
        },
        "hi": {
            "name": "फास्टिंग ब्लड ग्लूकोज (खाली पेट शुगर)",
            "what_it_is": "8–12 घंटे खाली पेट रहने के बाद रक्त में शुगर की मात्रा।",
            "low": "अधिक देर भूखे रहने से यह कम हो सकता है। चक्कर आने पर डॉक्टर से मिलें।",
            "high": "बढ़ा हुआ मान तनाव, कम नींद या शुगर नियंत्रण में बदलाव के कारण हो सकता है। केवल एक रिपोर्ट से डायबिटीज तय नहीं होती—डॉक्टर HbA1c या दोबारा जांच की सलाह दे सकते हैं।",
            "normal": "आपका खाली पेट ब्लड शुगर सामान्य सीमा में है।",
        },
    },
    "HBA1C": {
        "en": {
            "name": "HbA1c (3-Month Average Sugar)",
            "what_it_is": "Shows your average blood sugar level over the past 2–3 months.",
            "low": "Lower HbA1c generally indicates low average sugar, though anemia can sometimes affect readings.",
            "high": "A value above the range suggests higher average blood sugar over recent months. Lifestyle guidance and a medical review help plan gentle next steps.",
            "normal": "Your 3-month average blood sugar marker is within the printed reference range.",
        },
        "kn": {
            "name": "HbA1c (3 ತಿಂಗಳ ಸರಾಸರಿ ಸಕ್ಕರೆ)",
            "what_it_is": "ಕಳೆದ 2–3 ತಿಂಗಳ ರಕ್ತದ ಸಕ್ಕರೆಯ ಸರಾಸರಿ ಮಟ್ಟವನ್ನು ತೋರಿಸುತ್ತದೆ.",
            "low": "ಕಡಿಮೆ ಮೌಲ್ಯವು ಸಾಮಾನ್ಯವಾಗಿ ಕಡಿಮೆ ಸರಾಸರಿ ಸಕ್ಕರೆಯನ್ನು ಸೂಚಿಸುತ್ತದೆ.",
            "high": "ಹೆಚ್ಚಿನ ಮೌಲ್ಯವು ಇತ್ತೀಚಿನ ತಿಂಗಳುಗಳಲ್ಲಿ ಸರಾಸರಿ ಸಕ್ಕರೆ ಹೆಚ್ಚಾಗಿರುವುದನ್ನು ಸೂಚಿಸುತ್ತದೆ. ಆಹಾರ ಮತ್ತು ಜೀವನಶೈಲಿ ಸಲಹೆಗಾಗಿ ವೈದ್ಯರನ್ನು ಭೇಟಿ ಮಾಡಿ.",
            "normal": "ನಿಮ್ಮ 3 ತಿಂಗಳ ಸರಾಸರಿ ಸಕ್ಕರೆ ಮಟ್ಟ ಸಾಮಾನ್ಯ ವ್ಯಾಪ್ತಿಯಲ್ಲಿದೆ.",
        },
        "hi": {
            "name": "HbA1c (3 महीने का औसत शुगर)",
            "what_it_is": "पिछले 2–3 महीनों के औसत ब्लड शुगर स्तर को दर्शाता है।",
            "low": "कम मान सामान्यतः कम औसत शुगर को दर्शाता है।",
            "high": "सीमा से अधिक मान पिछले महीनों में बढ़े औसत शुगर का संकेत है। सही मार्गदर्शन के लिए डॉक्टर से परामर्श करें।",
            "normal": "आपका 3 महीने का औसत शुगर सामान्य सीमा में है।",
        },
    },
    "TOTAL_CHOLESTEROL": {
        "en": {
            "name": "Total Cholesterol",
            "what_it_is": "Overall cholesterol circulating in your blood, including protective HDL and LDL.",
            "low": "Low cholesterol is usually not concerning unless advised otherwise by your clinician.",
            "high": "Mildly raised cholesterol is common and often responds well to balanced diet, movement, and physician review.",
            "normal": "Your total cholesterol is within the printed reference range.",
        },
        "kn": {
            "name": "ಒಟ್ಟು ಕೊಲೆಸ್ಟ್ರಾಲ್ (Total Cholesterol)",
            "what_it_is": "ರಕ್ತದಲ್ಲಿರುವ ಒಟ್ಟು ಕೊಬ್ಬಿನ ಪ್ರಮಾಣ (HDL ಮತ್ತು LDL ಸೇರಿದಂತೆ).",
            "low": "ಕಡಿಮೆ ಮೌಲ್ಯ ಸಾಮಾನ್ಯವಾಗಿ ಆತಂಕಕಾರಿಯಲ್ಲ.",
            "high": "ಸ್ವಲ್ಪ ಹೆಚ್ಚಿರುವ ಕೊಲೆಸ್ಟ್ರಾಲ್ ಸಮತೋಲಿತ ಆಹಾರ, ವ್ಯಾಯಾಮ ಮತ್ತು ವೈದ್ಯರ ಸಲಹೆಯಿಂದ ನಿಯಂತ್ರಿಸಬಹುದು.",
            "normal": "ನಿಮ್ಮ ಒಟ್ಟು ಕೊಲೆಸ್ಟ್ರಾಲ್ ಸಾಮಾನ್ಯ ವ್ಯಾಪ್ತಿಯಲ್ಲಿದೆ.",
        },
        "hi": {
            "name": "कुल कोलेस्ट्रॉल (Total Cholesterol)",
            "what_it_is": "रक्त में मौजूद कुल कोलेस्ट्रॉल (अच्छे HDL और LDL सहित)।",
            "low": "कम कोलेस्ट्रॉल आमतौर पर चिंताजनक नहीं होता।",
            "high": "थोड़ा बढ़ा हुआ कोलेस्ट्रॉल संतुलित आहार, व्यायाम और डॉक्टर की सलाह से सुधर सकता है।",
            "normal": "आपका कुल कोलेस्ट्रॉल सामान्य सीमा में है।",
        },
    },
    "LDL": {
        "en": {
            "name": "LDL Cholesterol",
            "what_it_is": "Often called 'low-density' cholesterol; excess amounts can build up in blood vessels over time.",
            "low": "Low LDL is generally favorable.",
            "high": "Higher LDL is a modifiable cardiovascular marker—your doctor looks at your full lipid profile and lifestyle together.",
            "normal": "Your LDL cholesterol is within the printed reference range.",
        },
        "kn": {
            "name": "LDL ಕೊಲೆಸ್ಟ್ರಾಲ್",
            "what_it_is": "ಹೆಚ್ಚಾದರೆ ರಕ್ತನಾಳಗಳಲ್ಲಿ ಸಂಗ್ರಹವಾಗಬಹುದಾದ ಕೊಲೆಸ್ಟ್ರಾಲ್ ಪ್ರಕಾರ.",
            "low": "ಕಡಿಮೆ LDL ಸಾಮಾನ್ಯವಾಗಿ ಉತ್ತಮವಾಗಿದೆ.",
            "high": "ಹೆಚ್ಚಿನ LDL ಅನ್ನು ಆಹಾರ ಮತ್ತು ವೈದ್ಯರ ಸಲಹೆಯಿಂದ ನಿಯಂತ್ರಿಸಬಹುದು.",
            "normal": "ನಿಮ್ಮ LDL ಕೊಲೆಸ್ಟ್ರಾಲ್ ಸಾಮಾನ್ಯ ವ್ಯಾಪ್ತಿಯಲ್ಲಿದೆ.",
        },
        "hi": {
            "name": "LDL कोलेस्ट्रॉल",
            "what_it_is": "अधिक मात्रा होने पर यह नसों में जमा हो सकता है।",
            "low": "कम LDL सामान्यतः अच्छा माना जाता है।",
            "high": "बढ़े हुए LDL को खानपान, व्यायाम और डॉक्टर के मार्गदर्शन से नियंत्रित किया जा सकता है।",
            "normal": "आपका LDL कोलेस्ट्रॉल सामान्य सीमा में है।",
        },
    },
    "HDL": {
        "en": {
            "name": "HDL Cholesterol",
            "what_it_is": "Protective cholesterol that helps clear excess fats from the bloodstream.",
            "low": "Slightly low HDL can often improve with regular physical activity and healthy fats.",
            "high": "Higher HDL is usually protective.",
            "normal": "Your protective HDL cholesterol is within the printed reference range.",
        },
        "kn": {
            "name": "HDL ಕೊಲೆಸ್ಟ್ರಾಲ್",
            "what_it_is": "ರಕ್ತದಿಂದ ಹೆಚ್ಚುವರಿ ಕೊಬ್ಬನ್ನು ತೆಗೆದುಹಾಕುವ ರಕ್ಷಣಾತ್ಮಕ ಕೊಲೆಸ್ಟ್ರಾಲ್.",
            "low": "ನಿಯಮಿತ ವ್ಯಾಯಾಮ ಮತ್ತು ಆರೋಗ್ಯಕರ ಆಹಾರದಿಂದ HDL ಮಟ್ಟವನ್ನು ಹೆಚ್ಚಿಸಬಹುದು.",
            "high": "ಹೆಚ್ಚಿನ HDL ಸಾಮಾನ್ಯವಾಗಿ ಹೃದಯಕ್ಕೆ ರಕ್ಷಣಾತ್ಮಕವಾಗಿದೆ.",
            "normal": "ನಿಮ್ಮ HDL ಕೊಲೆಸ್ಟ್ರಾಲ್ ಸಾಮಾನ್ಯ ವ್ಯಾಪ್ತಿಯಲ್ಲಿದೆ.",
        },
        "hi": {
            "name": "HDL कोलेस्ट्रॉल",
            "what_it_is": "सुरक्षात्मक कोलेस्ट्रॉल जो अतिरिक्त वसा को साफ करने में मदद करता है।",
            "low": "नियमित व्यायाम और स्वस्थ आहार से HDL बढ़ाया जा सकता है।",
            "high": "उच्च HDL आमतौर पर लाभदायक होता है।",
            "normal": "आपका HDL कोलेस्ट्रॉल सामान्य सीमा में है।",
        },
    },
    "TRIGLYCERIDES": {
        "en": {
            "name": "Triglycerides",
            "what_it_is": "A type of fat in the blood influenced by recent meals, sugars, and metabolism.",
            "low": "Low triglycerides are usually not an issue.",
            "high": "Levels can rise after recent meals or high-carbohydrate foods. Discuss fasting conditions and diet tips with your doctor.",
            "normal": "Your triglyceride level is within the printed reference range.",
        },
        "kn": {
            "name": "ಟ್ರೈಗ್ಲಿಸರೈಡ್ಸ್ (Triglycerides)",
            "what_it_is": "ರಕ್ತದಲ್ಲಿರುವ ಒಂದು ಬಗೆಯ ಕೊಬ್ಬು; ಆಹಾರ ಮತ್ತು ಸಕ್ಕರೆಯಿಂದ ಪ್ರಭಾವಿತವಾಗುತ್ತದೆ.",
            "low": "ಕಡಿಮೆ ಮಟ್ಟ ಸಾಮಾನ್ಯವಾಗಿ ಸಮಸ್ಯೆಯಲ್ಲ.",
            "high": "ಇತ್ತೀಚಿನ ಊಟ ಅಥವಾ ಸಿಹಿ ಆಹಾರದಿಂದ ಮಟ್ಟ ಹೆಚ್ಚಾಗಬಹುದು. ವೈದ್ಯರ ಸಲಹೆ ಪಡೆಯಿರಿ.",
            "normal": "ನಿಮ್ಮ ಟ್ರೈಗ್ಲಿಸರೈಡ್ಸ್ ಮಟ್ಟ ಸಾಮಾನ್ಯ ವ್ಯಾಪ್ತಿಯಲ್ಲಿದೆ.",
        },
        "hi": {
            "name": "ट्राइग्लिसराइड्स (Triglycerides)",
            "what_it_is": "रक्त में मौजूद एक प्रकार की वसा जो भोजन और मीठे से प्रभावित होती है।",
            "low": "कम स्तर आमतौर पर चिंता की बात नहीं है।",
            "high": "हाल के भोजन या अधिक कार्बोहाइड्रेट से यह बढ़ सकता है। डॉक्टर से सलाह लें।",
            "normal": "आपका ट्राइग्लिसराइड्स स्तर सामान्य सीमा में है।",
        },
    },
    "CREATININE": {
        "en": {
            "name": "Serum Creatinine",
            "what_it_is": "A natural muscle waste marker filtered by your kidneys.",
            "low": "Slightly low creatinine is rarely concerning and can relate to lower muscle mass.",
            "high": "A mild rise can happen with dehydration, intense exercise, or kidney strain. Your doctor can interpret it alongside hydration and other kidney markers.",
            "normal": "Your kidney filtration marker is within the printed reference range.",
        },
        "kn": {
            "name": "ಸೀರಮ್ ಕ್ರಿಯೇಟಿನೈನ್ (Creatinine)",
            "what_it_is": "ಮೂತ್ರಪಿಂಡಗಳು (kidneys) ಶೋಧಿಸುವ ನೈಸರ್ಗಿಕ ತ್ಯಾಜ್ಯ ಪ್ರಮಾಣ.",
            "low": "ಸ್ವಲ್ಪ ಕಡಿಮೆಯಿದ್ದರೆ ಸಾಮಾನ್ಯವಾಗಿ ಆತಂಕ ಬೇಡ.",
            "high": "ನೀರಿನ ಕೊರತೆ ಅಥವಾ ಹೆಚ್ಚು ವ್ಯಾಯಾಮದಿಂದ ಸ್ವಲ್ಪ ಹೆಚ್ಚಾಗಬಹುದು. ವೈದ್ಯರೊಂದಿಗೆ ಪರಿಶೀಲಿಸಿ.",
            "normal": "ನಿಮ್ಮ ಕ್ರಿಯೇಟಿನೈನ್ ಮಟ್ಟ ಸಾಮಾನ್ಯ ವ್ಯಾಪ್ತಿಯಲ್ಲಿದೆ.",
        },
        "hi": {
            "name": "सीरम क्रिएटिनिन (Creatinine)",
            "what_it_is": "एक प्राकृतिक अपशिष्ट पदार्थ जिसे गुर्दे (किडनी) छानते हैं।",
            "low": "थोड़ा कम होना आमतौर पर चिंता का विषय नहीं है।",
            "high": "पानी की कमी या भारी व्यायाम से भी यह थोड़ा बढ़ सकता है। सही मूल्यांकन के लिए डॉक्टर से मिलें।",
            "normal": "आपका क्रिएटिनिन स्तर सामान्य सीमा में है।",
        },
    },
    "TSH": {
        "en": {
            "name": "Thyroid Stimulating Hormone (TSH)",
            "what_it_is": "Signals your thyroid gland to regulate energy and metabolism.",
            "low": "A lower TSH can suggest an overactive thyroid signal; a doctor usually checks Free T3/T4 alongside it.",
            "high": "A higher TSH can suggest your thyroid needs extra stimulation; repeat testing and a doctor consultation are standard next steps.",
            "normal": "Your thyroid signaling hormone is within the printed reference range.",
        },
        "kn": {
            "name": "ಥೈರಾಯ್ಡ್ ಹಾರ್ಮೋನ್ (TSH)",
            "what_it_is": "ದೇಹದ ಶಕ್ತಿ ಮತ್ತು ಚಯಾಪಚಯವನ್ನು ನಿಯಂತ್ರಿಸುವ ಥೈರಾಯ್ಡ್ ಗ್ರಂಥಿಯ ಸಂಕೇತ ಹಾರ್ಮೋನ್.",
            "low": "ಕಡಿಮೆ TSH ಇದ್ದರೆ ವೈದ್ಯರು T3/T4 ಪರೀಕ್ಷೆ ಮಾಡಲು ಸೂಚಿಸಬಹುದು.",
            "high": "ಹೆಚ್ಚಿನ TSH ಇದ್ದರೆ ಥೈರಾಯ್ಡ್ ಕಾರ್ಯದ ಬಗ್ಗೆ ವೈದ್ಯರ ಸಲಹೆ ಪಡೆಯುವುದು ಒಳ್ಳೆಯದು.",
            "normal": "ನಿಮ್ಮ TSH ಮಟ್ಟ ಸಾಮಾನ್ಯ ವ್ಯಾಪ್ತಿಯಲ್ಲಿದೆ.",
        },
        "hi": {
            "name": "थायराइड स्टिमुलेटिंग हार्मोन (TSH)",
            "what_it_is": "शरीर की ऊर्जा और मेटाबॉलिज्म को नियंत्रित करने वाला हार्मोन।",
            "low": "कम TSH होने पर डॉक्टर T3/T4 की जांच करा सकते हैं।",
            "high": "अधिक TSH होने पर डॉक्टर की सलाह से आगे की जांच और देखभाल तय की जाती है।",
            "normal": "आपका TSH स्तर सामान्य सीमा में है।",
        },
    },
    "PLATELETS": {
        "en": {
            "name": "Platelet Count",
            "what_it_is": "Tiny blood cell fragments that help stop bleeding and form clots.",
            "low": "A lower platelet count can occur temporarily during viral fevers. Prompt doctor review is recommended if significantly low.",
            "high": "A mild increase can be reactive after inflammation or iron deficiency. Review with your physician.",
            "normal": "Your platelet count is within the printed reference range.",
        },
        "kn": {
            "name": "ಪ್ಲೇಟ್‌ಲೆಟ್ ಸಂಖ್ಯೆ (Platelets)",
            "what_it_is": "ರಕ್ತಸ್ರಾವವನ್ನು ನಿಲ್ಲಿಸಲು ಸಹಾಯ ಮಾಡುವ ರಕ್ತದ ಕಣಗಳು.",
            "low": "ವೈರಲ್ ಜ್ವರದ ಸಮಯದಲ್ಲಿ ತಾತ್ಕಾಲಿಕವಾಗಿ ಕಡಿಮೆಯಾಗಬಹುದು. ವೈದ್ಯರ ಸಲಹೆ ಪಡೆಯಿರಿ.",
            "high": "ಉರಿಯೂತದ ನಂತರ ಸ್ವಲ್ಪ ಹೆಚ್ಚಾಗಬಹುದು. ವೈದ್ಯರೊಂದಿಗೆ ಪರಿಶೀಲಿಸಿ.",
            "normal": "ನಿಮ್ಮ ಪ್ಲೇಟ್‌ಲೆಟ್ ಸಂಖ್ಯೆ ಸಾಮಾನ್ಯ ವ್ಯಾಪ್ತಿಯಲ್ಲಿದೆ.",
        },
        "hi": {
            "name": "प्लेटलेट काउंट (Platelets)",
            "what_it_is": "छोटी रक्त कोशिकाएं जो रक्तस्राव रोकने में मदद करती हैं।",
            "low": "वायरल बुखार के दौरान यह अस्थायी रूप से कम हो सकता है। काफी कम होने पर तुरंत डॉक्टर को दिखाएं।",
            "high": "सूजन या आयरन की कमी के कारण हल्की बढ़ोतरी हो सकती है। डॉक्टर से परामर्श लें।",
            "normal": "आपका प्लेटलेट काउंट सामान्य सीमा में है।",
        },
    },
}

UI_TEMPLATES: dict[str, dict[str, str]] = {
    "en": {
        "headline": "Patient-Friendly Medical Report Summary",
        "calm_guidance": (
            "Please read these notes calmly: a value outside the printed reference range does NOT automatically mean a serious disease. "
            "Lab ranges are general guides and can vary with hydration, recent meals, sleep, or temporary infections. "
            "This summary is educational and does not diagnose conditions—always discuss results with a qualified doctor."
        ),
        "all_normal": "All recognized parameters in this report fall within their printed reference ranges.",
        "some_abnormal": "{count} parameter(s) appeared outside the printed reference range. Review the calm explanations below and share this report with your doctor at your next visit.",
        "no_params": "No standard numeric parameters were recognized in the extracted text. You can still view the verification checks and encrypted document.",
        "consult_doctor": "Important: Consult a qualified physician promptly if you experience symptoms such as chest pain, high persistent fever, severe dizziness, shortness of breath, or if any value is marked critical.",
        "status_normal": "Within Range",
        "status_low": "Below Range",
        "status_high": "Above Range",
        "status_unknown": "Needs Review",
    },
    "kn": {
        "headline": "ರೋಗಿ-ಸ್ನೇಹಿ ವೈದ್ಯಕೀಯ ವರದಿ ಸಾರಾಂಶ",
        "calm_guidance": (
            "ದಯವಿಟ್ಟು ಶಾಂತವಾಗಿ ಓದಿ: ಮುದ್ರಿತ ಸಾಮಾನ್ಯ ವ್ಯಾಪ್ತಿಯ ಹೊರಗಿನ ಮೌಲ್ಯವು ತಕ್ಷಣವೇ ಗಂಭೀರ ಕಾಯಿಲೆ ಎಂದರ್ಥವಲ್ಲ. "
            "ನೀರಿನ ಪ್ರಮಾಣ, ಇತ್ತೀಚಿನ ಊಟ, ನಿದ್ರೆ ಅಥವಾ ತಾತ್ಕಾಲಿಕ ಸೋಂಕುಗಳಿಂದಲೂ ಮೌಲ್ಯಗಳು ಬದಲಾಗಬಹುದು. "
            "ಈ ಸಾರಾಂಶವು ಕೇವಲ ಮಾಹಿತಿಗಾಗಿ ಮಾತ್ರ—ಯಾವುದೇ ರೋಗನಿರ್ಣಯಕ್ಕಾಗಿ ಅರ್ಹ ವೈದ್ಯರನ್ನು ಸಂಪರ್ಕಿಸಿ."
        ),
        "all_normal": "ಈ ವರದಿಯಲ್ಲಿ ಗುರುತಿಸಲಾದ ಎಲ್ಲಾ ಪರೀಕ್ಷಾ ಮೌಲ್ಯಗಳು ಸಾಮಾನ್ಯ ವ್ಯಾಪ್ತಿಯಲ್ಲಿವೆ.",
        "some_abnormal": "{count} ಪರೀಕ್ಷಾ ಮೌಲ್ಯ(ಗಳು) ಸಾಮಾನ್ಯ ವ್ಯಾಪ್ತಿಯ ಹೊರಗಿವೆ. ಕೆಳಗಿನ ಸರಳ ವಿವರಣೆಯನ್ನು ಓದಿ ಮತ್ತು ನಿಮ್ಮ ವೈದ್ಯರೊಂದಿಗೆ ಚರ್ಚಿಸಿ.",
        "no_params": "ತೆಗೆದ ಪಠ್ಯದಲ್ಲಿ ಮಾನ್ಯ ಸಂಖ್ಯಾ ಪರೀಕ್ಷಾ ಮೌಲ್ಯಗಳು ಕಂಡುಬಂದಿಲ್ಲ.",
        "consult_doctor": "ಮುಖ್ಯ ಸೂಚನೆ: ಎದೆ ನೋವು, ನಿರಂತರ ಜ್ವರ, ತೀವ್ರ ತಲೆಸುತ್ತು, ಉಸಿರಾಟದ ತೊಂದರೆ ಇದ್ದರೆ ತಕ್ಷಣ ಅರ್ಹ ವೈದ್ಯರನ್ನು ಭೇಟಿ ಮಾಡಿ.",
        "status_normal": "ಸಾಮಾನ್ಯ ವ್ಯಾಪ್ತಿ",
        "status_low": "ವ್ಯಾಪ್ತಿಗಿಂತ ಕಡಿಮೆ",
        "status_high": "ವ್ಯಾಪ್ತಿಗಿಂತ ಹೆಚ್ಚು",
        "status_unknown": "ಪರಿಶೀಲನೆ ಅಗತ್ಯ",
    },
    "hi": {
        "headline": "सरल और रोगी-अनुकूल मेडिकल रिपोर्ट सारांश",
        "calm_guidance": (
            "कृपया शांत मन से पढ़ें: संदर्भ सीमा से बाहर का कोई मान अपने आप किसी गंभीर बीमारी का मतलब नहीं होता। "
            "पानी की मात्रा, हाल का भोजन, नींद या हल्के संक्रमण से भी मान बदल सकते हैं। "
            "यह सारांश केवल आपकी समझ के लिए है और किसी बीमारी का निदान नहीं करता—सही सलाह के लिए योग्य डॉक्टर से परामर्श करें।"
        ),
        "all_normal": "इस रिपोर्ट में पहचाने गए सभी पैरामीटर सामान्य संदर्भ सीमा के भीतर हैं।",
        "some_abnormal": "{count} पैरामीटर सामान्य संदर्भ सीमा से बाहर पाए गए हैं। नीचे सरल जानकारी पढ़ें और अपने डॉक्टर से इस पर चर्चा करें।",
        "no_params": "निकाले गए पाठ में कोई मानक संख्यात्मक पैरामीटर नहीं मिला।",
        "consult_doctor": "महत्वपूर्ण: सीने में दर्द, लगातार तेज बुखार, अत्यधिक चक्कर या सांस फूलने जैसे लक्षण हों तो तुरंत योग्य डॉक्टर से मिलें।",
        "status_normal": "सामान्य सीमा में",
        "status_low": "सीमा से कम",
        "status_high": "सीमा से अधिक",
        "status_unknown": "समीक्षा आवश्यक",
    },
}


def build_multilingual_explanation(
    report: MedicalReport,
    parameters: list[ExtractedParameter],
    lang: str = "en",
) -> dict[str, Any]:
    """Generate a calm, patient-friendly, multilingual explanation for a verified report."""
    lang_code = lang if lang in SUPPORTED_LANGUAGES else "en"
    tpl = UI_TEMPLATES[lang_code]

    abnormal_count = sum(1 for p in parameters if p.status in {"low", "high"})
    if not parameters:
        overview = tpl["no_params"]
    elif abnormal_count == 0:
        overview = tpl["all_normal"]
    else:
        overview = tpl["some_abnormal"].format(count=abnormal_count)

    param_cards: list[dict[str, Any]] = []
    for p in parameters:
        entry = PARAMETER_EXPLANATIONS.get(p.parameter_code, {}).get(lang_code)
        if entry:
            display_name = entry["name"]
            what_it_is = entry["what_it_is"]
            guidance = entry.get(p.status, entry["normal"])
        else:
            display_name = p.parameter_name
            what_it_is = (
                "Measured laboratory health indicator."
                if lang_code == "en"
                else ("ಪ್ರಯೋಗಾಲಯ ಆರೋಗ್ಯ ಸೂಚಕ." if lang_code == "kn" else "प्रयोगशाला स्वास्थ्य संकेतक।")
            )
            if p.status == "normal":
                guidance = tpl["status_normal"]
            elif p.status in {"low", "high"}:
                guidance = (
                    "Outside the printed reference range. Please review calmly with your doctor."
                    if lang_code == "en"
                    else (
                        "ಸಾಮಾನ್ಯ ವ್ಯಾಪ್ತಿಯ ಹೊರಗಿದೆ. ವೈದ್ಯರೊಂದಿಗೆ ಶಾಂತವಾಗಿ ಪರಿಶೀಲಿಸಿ."
                        if lang_code == "kn"
                        else "सामान्य सीमा से बाहर है। कृपया अपने डॉक्टर से इस पर चर्चा करें।"
                    )
                )
            else:
                guidance = tpl["status_unknown"]

        status_label = tpl.get(f"status_{p.status}", tpl["status_unknown"])
        ref_str = (
            f"{p.ref_low} – {p.ref_high} {p.unit or ''}".strip()
            if p.ref_low is not None and p.ref_high is not None
            else "N/A"
        )
        param_cards.append(
            {
                "parameter_code": p.parameter_code,
                "display_name": display_name,
                "value": p.value_text,
                "unit": p.unit or "",
                "reference_range": ref_str,
                "status": p.status,
                "status_label": status_label,
                "what_it_is": what_it_is,
                "calm_explanation": guidance,
            }
        )

    return {
        "report_id": report.id,
        "language": lang_code,
        "headline": tpl["headline"],
        "overview": overview,
        "calm_guidance": tpl["calm_guidance"],
        "doctor_consultation_note": tpl["consult_doctor"],
        "verification_status": report.verification_status,
        "verification_summary": report.verification_summary,
        "abnormal_count": abnormal_count,
        "parameters": param_cards,
    }
