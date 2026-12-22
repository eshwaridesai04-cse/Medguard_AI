"""
Universal layered medical report classifier.

Identifies report category and subtype from OCR text using:
1. Document headings & structural section markers
2. Domain-specific terminology & test/modality names
3. Table / key-value structure cues
4. Weighted keyword & regex pattern scoring
5. Confidence calibration & ambiguity detection

ML classification hook is intentionally NOT activated until a suitably
labelled, authorized dataset is trained and evaluated.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Optional

from app.ai.ocr_engine import OCRPageResult

SUPPORTED_CATEGORIES: tuple[str, ...] = (
    "laboratory",
    "radiology",
    "cardiology",
    "pathology",
    "prescription",
    "discharge_summary",
    "consultation_note",
    "operative_report",
    "other_clinical",
    "unknown",
)

SUPPORTED_SUBTYPES_BY_CATEGORY: dict[str, tuple[str, ...]] = {
    "laboratory": (
        "cbc",
        "blood_glucose",
        "lipid_profile",
        "thyroid_profile",
        "liver_function",
        "kidney_function",
        "urine_examination",
        "other_lab",
    ),
    "radiology": (
        "ct_paranasal_sinuses",
        "ct_scan",
        "mri",
        "xray",
        "ultrasound",
        "mammography",
        "other_imaging",
    ),
    "cardiology": (
        "ecg",
        "echo",
        "tmt",
        "other_cardiac",
    ),
    "pathology": (
        "histopathology",
        "biopsy",
        "cytology",
        "other_pathology",
    ),
    "prescription": ("prescription",),
    "discharge_summary": ("discharge_summary",),
    "consultation_note": ("consultation_note",),
    "operative_report": ("operative_report",),
    "other_clinical": ("other_clinical",),
    "unknown": ("unknown",),
}

CATEGORY_DISPLAY_LABELS: dict[str, str] = {
    "laboratory": "Laboratory Report",
    "radiology": "Radiology / Imaging Report",
    "cardiology": "Cardiology Report",
    "pathology": "Pathology Report",
    "prescription": "Prescription",
    "discharge_summary": "Discharge Summary",
    "consultation_note": "Consultation Note",
    "operative_report": "Operative Report",
    "other_clinical": "Other Clinical Document",
    "unknown": "Unknown / Unsupported Document",
}

SUBTYPE_DISPLAY_LABELS: dict[str, str] = {
    "cbc": "Complete Blood Count (CBC)",
    "blood_glucose": "Blood Glucose / Diabetes Panel",
    "lipid_profile": "Lipid Profile",
    "thyroid_profile": "Thyroid Profile",
    "liver_function": "Liver Function Test (LFT)",
    "kidney_function": "Kidney Function Test (KFT / RFT)",
    "urine_examination": "Urine Examination",
    "other_lab": "Other Laboratory Investigation",
    "ct_paranasal_sinuses": "CT Paranasal Sinuses",
    "ct_scan": "CT Scan",
    "mri": "MRI Scan",
    "xray": "X-Ray",
    "ultrasound": "Ultrasound (USG)",
    "mammography": "Mammography",
    "other_imaging": "Other Imaging Report",
    "ecg": "ECG / Electrocardiogram",
    "echo": "Echocardiogram (ECHO)",
    "tmt": "Treadmill Test (TMT)",
    "other_cardiac": "Other Cardiac Investigation",
    "histopathology": "Histopathology Report",
    "biopsy": "Biopsy Report",
    "cytology": "Cytology / FNAC Report",
    "other_pathology": "Other Pathology Report",
    "prescription": "Medical Prescription",
    "discharge_summary": "Discharge Summary",
    "consultation_note": "Consultation Note",
    "operative_report": "Operative Report",
    "other_clinical": "Other Clinical Document",
    "unknown": "Unknown / Unsupported",
}

LOW_CONFIDENCE_THRESHOLD = 0.55
AMBIGUITY_MARGIN = 0.14

NON_MEDICAL_REJECTION_MESSAGE = (
    "This document does not appear to be a supported medical report. "
    "MedGuard AI currently generates explanations only for supported medical documents. "
    "Please upload a valid medical report."
)
UNCERTAIN_DOCUMENT_MESSAGE = (
    "We could not confidently identify this document as a supported medical report. "
    "Please upload a clearer medical document."
)


@dataclass(frozen=True)
class _RulePattern:
    pattern: str
    weight: float
    label: str
    is_heading: bool = False


@dataclass(frozen=True)
class _SubtypeSpec:
    category: str
    subtype: str
    rules: tuple[_RulePattern, ...]


@dataclass
class ClassificationCandidate:
    category: str
    subtype: str
    score: float
    confidence: float
    evidence: list[str] = field(default_factory=list)


@dataclass
class ReportClassificationResult:
    category: str
    subtype: str
    category_label: str
    subtype_label: str
    confidence: float
    classification_method: str
    needs_user_confirmation: bool
    ambiguity_reason: Optional[str]
    evidence: list[str] = field(default_factory=list)
    alternatives: list[ClassificationCandidate] = field(default_factory=list)
    ml_classifier_status: str = "pending_dataset"
    document_status: str = "supported"  # supported | non_medical | uncertain

    def to_dict(self) -> dict:
        return {
            "category": self.category,
            "subtype": self.subtype,
            "category_label": self.category_label,
            "subtype_label": self.subtype_label,
            "confidence": self.confidence,
            "classification_method": self.classification_method,
            "needs_user_confirmation": self.needs_user_confirmation,
            "ambiguity_reason": self.ambiguity_reason,
            "evidence": self.evidence,
            "document_status": self.document_status,
            "alternatives": [
                {
                    "category": a.category,
                    "subtype": a.subtype,
                    "score": a.score,
                    "confidence": a.confidence,
                    "evidence": a.evidence,
                }
                for a in self.alternatives
            ],
            "ml_classifier_status": self.ml_classifier_status,
        }


_SUBTYPE_SPECS: tuple[_SubtypeSpec, ...] = (
    # --- Laboratory ---
    _SubtypeSpec(
        category="laboratory",
        subtype="cbc",
        rules=(
            _RulePattern(r"\b(?:complete\s+blood\s+count|cbc|hemogram|haemogram)\b", 5.0, "CBC heading", True),
            _RulePattern(r"\b(?:hemoglobin|haemoglobin|hgb)\b", 2.5, "hemoglobin"),
            _RulePattern(r"\b(?:wbc|total\s+leukocyte\s+count|tlc|white\s+blood\s+cell)\b", 2.5, "WBC"),
            _RulePattern(r"\b(?:rbc|red\s+blood\s+cell|erythrocyte)\b", 2.2, "RBC"),
            _RulePattern(r"\b(?:platelet(?:s)?|plt)\b", 2.2, "platelets"),
            _RulePattern(r"\b(?:hematocrit|haematocrit|pcv|mcv|mch|mchc|rdw)\b", 2.0, "RBC indices"),
            _RulePattern(r"\b(?:neutrophils?|lymphocytes?|monocytes?|eosinophils?|basophils?)\b", 1.8, "differential"),
        ),
    ),
    _SubtypeSpec(
        category="laboratory",
        subtype="blood_glucose",
        rules=(
            _RulePattern(r"\b(?:blood\s+glucose|glucose\s+test|diabetes\s+panel|glycemic|blood\s+sugar)\b", 4.5, "glucose heading", True),
            _RulePattern(r"\b(?:fasting\s+(?:blood\s+|plasma\s+)?glucose|fbs|fpg)\b", 3.2, "fasting glucose"),
            _RulePattern(r"\b(?:post\s*prandial|ppbs|random\s+blood\s+sugar|rbs)\b", 3.0, "PPBS/RBS"),
            _RulePattern(r"\b(?:hba1c|glycated\s+hemoglobin|glycosylated\s+hemoglobin)\b", 3.8, "HbA1c"),
            _RulePattern(r"\b(?:ogtt|oral\s+glucose\s+tolerance)\b", 3.5, "OGTT"),
        ),
    ),
    _SubtypeSpec(
        category="laboratory",
        subtype="lipid_profile",
        rules=(
            _RulePattern(r"\b(?:lipid\s+profile|lipid\s+panel|cholesterol\s+profile)\b", 5.0, "lipid heading", True),
            _RulePattern(r"\b(?:total\s+cholesterol|serum\s+cholesterol)\b", 2.8, "total cholesterol"),
            _RulePattern(r"\b(?:ldl(?:-c|\s+cholesterol)?)\b", 2.6, "LDL"),
            _RulePattern(r"\b(?:hdl(?:-c|\s+cholesterol)?)\b", 2.6, "HDL"),
            _RulePattern(r"\b(?:triglycerides?|vldl)\b", 2.5, "triglycerides/VLDL"),
        ),
    ),
    _SubtypeSpec(
        category="laboratory",
        subtype="thyroid_profile",
        rules=(
            _RulePattern(r"\b(?:thyroid\s+(?:profile|function\s+test|panel)|tft)\b", 5.0, "thyroid heading", True),
            _RulePattern(r"\b(?:tsh|thyroid\s+stimulating\s+hormone)\b", 3.5, "TSH"),
            _RulePattern(r"\b(?:free\s+t3|ft3|total\s+t3|triiodothyronine)\b", 2.6, "T3"),
            _RulePattern(r"\b(?:free\s+t4|ft4|total\s+t4|thyroxine)\b", 2.6, "T4"),
            _RulePattern(r"\b(?:anti[\s-]?tpo|anti[\s-]?thyroglobulin)\b", 2.4, "thyroid antibodies"),
        ),
    ),
    _SubtypeSpec(
        category="laboratory",
        subtype="liver_function",
        rules=(
            _RulePattern(r"\b(?:liver\s+function\s+test|hepatic\s+panel|lft)\b", 5.0, "LFT heading", True),
            _RulePattern(r"\b(?:sgot|ast|sgpt|alt)\b", 2.8, "AST/ALT"),
            _RulePattern(r"\b(?:alkaline\s+phosphatase|alp|ggt)\b", 2.5, "ALP/GGT"),
            _RulePattern(r"\b(?:bilirubin|direct\s+bilirubin|indirect\s+bilirubin)\b", 2.8, "bilirubin"),
            _RulePattern(r"\b(?:serum\s+albumin|albumin|globulin|a/g\s+ratio)\b", 2.0, "albumin/globulin"),
        ),
    ),
    _SubtypeSpec(
        category="laboratory",
        subtype="kidney_function",
        rules=(
            _RulePattern(r"\b(?:kidney\s+function\s+test|renal\s+function\s+test|kft|rft|renal\s+panel)\b", 5.0, "KFT/RFT heading", True),
            _RulePattern(r"\b(?:serum\s+creatinine|creatinine)\b", 3.2, "creatinine"),
            _RulePattern(r"\b(?:blood\s+urea\s+nitrogen|bun|urea)\b", 2.5, "urea/BUN"),
            _RulePattern(r"\b(?:egfr|estimated\s+gfr|uric\s+acid)\b", 2.4, "eGFR/uric acid"),
            _RulePattern(r"\b(?:serum\s+sodium|serum\s+potassium|serum\s+chloride|electrolytes?)\b", 1.8, "electrolytes"),
        ),
    ),
    _SubtypeSpec(
        category="laboratory",
        subtype="urine_examination",
        rules=(
            _RulePattern(r"\b(?:urine\s+(?:examination|routine|analysis|microscopy)|urinalysis)\b", 5.0, "urine heading", True),
            _RulePattern(r"\b(?:specific\s+gravity|pus\s+cells|epithelial\s+cells|nitrite|leukocyte\s+esterase)\b", 2.5, "urine microscopy"),
            _RulePattern(r"\b(?:urine\s+protein|urine\s+glucose|ketones|urobilinogen|casts)\b", 2.4, "urine dipstick"),
        ),
    ),
    _SubtypeSpec(
        category="laboratory",
        subtype="other_lab",
        rules=(
            _RulePattern(r"\b(?:laboratory\s+report|pathology\s+lab|clinical\s+biochemistry|reference\s+range|biological\s+ref)\b", 3.0, "lab structure", True),
            _RulePattern(r"\b(?:vitamin\s+d|vitamin\s+b12|ferritin|iron\s+profile|crp|esr|d-dimer|troponin)\b", 2.5, "other lab markers"),
            _RulePattern(r"\b(?:mg/dl|g/dl|mmol/l|miu/l|iu/l|ng/ml|pg/ml|u/l)\b", 1.4, "lab units"),
        ),
    ),
    # --- Radiology ---
    _SubtypeSpec(
        category="radiology",
        subtype="ct_paranasal_sinuses",
        rules=(
            _RulePattern(r"\b(?:ct\s+(?:scan\s+of\s+(?:the\s+)?)?paranasal\s+sinuses?|ct\s+pns)\b", 8.0, "CT PNS heading", True),
            _RulePattern(r"\b(?:paranasal\s+sinuses?|osteomeatal\s+units?)\b", 4.0, "paranasal sinus terms"),
            _RulePattern(r"\b(?:frontal|ethmoid|sphenoid|maxillary)\s+sinuses?\b", 3.0, "sinus anatomy"),
            _RulePattern(r"\b(?:nasal\s+septum|mucosal\s+thickening|sinus\s+opacification|air[\s-]?fluid\s+level)\b", 2.8, "sinus findings"),
            _RulePattern(r"\b(?:axial\s+ct|coronal|sagittal|reformatted|intravenous\s+contrast)\b", 2.0, "CT technique"),
            _RulePattern(r"\b(?:findings|impression|technique|clinical\s+indication|recommendation)\b", 1.2, "radiology section"),
        ),
    ),
    _SubtypeSpec(
        category="radiology",
        subtype="ct_scan",
        rules=(
            _RulePattern(r"\b(?:ct\s+scan|computed\s+tomography|cect|ncct|hrct)\b", 6.0, "CT heading", True),
            _RulePattern(r"\b(?:ct\s+(?:brain|head|chest|thorax|abdomen|pelvis|spine|kub|angiography))\b", 4.5, "CT region", True),
            _RulePattern(r"\b(?:hounsfield|axial\s+sections?|coronal|sagittal|iv\s+contrast|multi[\s-]?slice)\b", 2.4, "CT technique"),
            _RulePattern(r"\b(?:impression|findings|clinical\s+indication|technique|protocol)\b", 1.3, "radiology section"),
        ),
    ),
    _SubtypeSpec(
        category="radiology",
        subtype="mri",
        rules=(
            _RulePattern(r"\b(?:mri|magnetic\s+resonance\s+imaging|mr\s+angiography|mra|mrcp)\b", 6.0, "MRI heading", True),
            _RulePattern(r"\b(?:t1w|t2w|flair|dwi|diffusion[\s-]?weighted|gadolinium|sequence[s]?)\b", 3.0, "MRI sequences"),
            _RulePattern(r"\b(?:hyperintense|hypointense|isointense|signal\s+intensity)\b", 2.8, "MRI terminology"),
            _RulePattern(r"\b(?:impression|findings|clinical\s+indication|technique)\b", 1.2, "radiology section"),
        ),
    ),
    _SubtypeSpec(
        category="radiology",
        subtype="xray",
        rules=(
            _RulePattern(r"\b(?:x[\s-]?ray|radiograph(?:y)?|cxr|kub\s+x[\s-]?ray)\b", 6.0, "X-ray heading", True),
            _RulePattern(r"\b(?:pa\s+view|ap\s+view|lateral\s+view|erect\s+view|chest\s+pa)\b", 3.2, "X-ray view"),
            _RulePattern(r"\b(?:costophrenic|cardiothoracic|lung\s+fields?|bony\s+cage|mediastinum|hila|trachea)\b", 2.4, "X-ray anatomy"),
            _RulePattern(r"\b(?:impression|findings)\b", 1.1, "radiology section"),
        ),
    ),
    _SubtypeSpec(
        category="radiology",
        subtype="ultrasound",
        rules=(
            _RulePattern(r"\b(?:ultrasound|ultrasonography|usg|sonography|doppler)\b", 6.0, "USG heading", True),
            _RulePattern(r"\b(?:usg\s+(?:abdomen|pelvis|kub|thyroid|breast|neck|obstetric))\b", 4.5, "USG region", True),
            _RulePattern(r"\b(?:echotexture|echogenic|hypoechoic|hyperechoic|anechoic|sonographic|acoustic\s+shadow)\b", 2.8, "USG terminology"),
            _RulePattern(r"\b(?:impression|findings)\b", 1.1, "radiology section"),
        ),
    ),
    _SubtypeSpec(
        category="radiology",
        subtype="mammography",
        rules=(
            _RulePattern(r"\b(?:mammogram|mammography|tomosynthesis)\b", 6.5, "mammography heading", True),
            _RulePattern(r"\b(?:bi[\s-]?rads|microcalcifications?|cc\s+view|mlo\s+view|breast\s+density)\b", 3.5, "mammography terminology"),
        ),
    ),
    _SubtypeSpec(
        category="radiology",
        subtype="other_imaging",
        rules=(
            _RulePattern(r"\b(?:department\s+of\s+radiology|radiology\s+report|imaging\s+report|pet[\s-]?ct|dexa|bone\s+scan)\b", 4.5, "radiology heading", True),
            _RulePattern(r"\b(?:clinical\s+indication|protocol|technique|findings|impression)\b", 1.5, "radiology sections"),
        ),
    ),
    # --- Cardiology ---
    _SubtypeSpec(
        category="cardiology",
        subtype="ecg",
        rules=(
            _RulePattern(r"\b(?:ecg|ekg|electrocardiogram|12[\s-]?lead\s+ecg)\b", 6.0, "ECG heading", True),
            _RulePattern(r"\b(?:sinus\s+rhythm|sinus\s+tachycardia|sinus\s+bradycardia|atrial\s+fibrillation|heart\s+rate)\b", 2.8, "ECG rhythm"),
            _RulePattern(r"\b(?:pr\s+interval|qrs\s+duration|qt/qtc|qtc|st[\s-]?segment|t[\s-]?wave|axis)\b", 3.0, "ECG intervals"),
            _RulePattern(r"\b(?:bpm|ms\b)\b", 1.0, "cardiac units"),
        ),
    ),
    _SubtypeSpec(
        category="cardiology",
        subtype="echo",
        rules=(
            _RulePattern(r"\b(?:echocardiogram|echocardiography|2d\s+echo|echo\s+report|transthoracic\s+echo)\b", 6.0, "ECHO heading", True),
            _RulePattern(r"\b(?:ejection\s+fraction|lvef|left\s+ventricle|mitral\s+valve|aortic\s+valve|tricuspid)\b", 3.2, "ECHO anatomy"),
            _RulePattern(r"\b(?:regurgitation|stenosis|diastolic\s+dysfunction|wall\s+motion|lv\s+hypertrophy)\b", 2.5, "ECHO findings"),
        ),
    ),
    _SubtypeSpec(
        category="cardiology",
        subtype="tmt",
        rules=(
            _RulePattern(r"\b(?:tmt|treadmill\s+test|exercise\s+stress\s+test|stress\s+ecg|bruce\s+protocol)\b", 6.0, "TMT heading", True),
            _RulePattern(r"\b(?:mets|target\s+heart\s+rate|thr|duke\s+score|stage\s+[1-4]|st\s+depression)\b", 3.0, "TMT metrics"),
        ),
    ),
    _SubtypeSpec(
        category="cardiology",
        subtype="other_cardiac",
        rules=(
            _RulePattern(r"\b(?:cardiology\s+report|holter|angiogram|coronary\s+angiography|cardiac\s+investigation)\b", 4.5, "cardiology heading", True),
            _RulePattern(r"\b(?:rhythm|ventricular|atrial|myocardial|pericardial)\b", 1.8, "cardiac terms"),
        ),
    ),
    # --- Pathology ---
    _SubtypeSpec(
        category="pathology",
        subtype="biopsy",
        rules=(
            _RulePattern(r"\b(?:biopsy\s+report|core\s+biopsy|punch\s+biopsy|excisional\s+biopsy|incisional\s+biopsy)\b", 6.0, "biopsy heading", True),
            _RulePattern(r"\b(?:specimen|gross\s+(?:description|examination)|microscopic\s+(?:description|examination)|histopatholog)\b", 3.0, "pathology sections"),
        ),
    ),
    _SubtypeSpec(
        category="pathology",
        subtype="histopathology",
        rules=(
            _RulePattern(r"\b(?:histopathology|histopathological|surgical\s+pathology|anatomic\s+pathology)\b", 6.0, "histopathology heading", True),
            _RulePattern(r"\b(?:gross\s+description|microscopic\s+description|section[s]?\s+studied|h&e|staining|malignancy|benign)\b", 2.8, "histopathology sections"),
        ),
    ),
    _SubtypeSpec(
        category="pathology",
        subtype="cytology",
        rules=(
            _RulePattern(r"\b(?:cytology|fnac|fine\s+needle\s+aspiration|pap\s+smear|cervical\s+smear)\b", 6.0, "cytology heading", True),
            _RulePattern(r"\b(?:smear|cellularity|atypia|dysplasia|bethesda)\b", 2.8, "cytology terms"),
        ),
    ),
    _SubtypeSpec(
        category="pathology",
        subtype="other_pathology",
        rules=(
            _RulePattern(r"\b(?:specimen\s+type|gross\s+description|microscopic\s+examination|pathological\s+diagnosis)\b", 3.5, "pathology sections", True),
        ),
    ),
    # --- Other clinical documents ---
    _SubtypeSpec(
        category="prescription",
        subtype="prescription",
        rules=(
            _RulePattern(r"\b(?:prescription|rx\b|rx:|medication\s+list)\b", 5.5, "prescription heading", True),
            _RulePattern(r"\b(?:tab\.?|tablet[s]?|cap\.?|capsule[s]?|syp\.?|syrup|inj\.?|drops?)\b", 2.4, "formulation"),
            _RulePattern(r"\b(?:od\b|bd\b|bid\b|tid\b|tds\b|qid\b|hs\b|sos\b|once\s+daily|twice\s+daily|after\s+food|before\s+food)\b", 2.2, "dosing schedule"),
            _RulePattern(r"\b(?:prescribed\s+by|dr\.?\s+[a-z]|reg\.?\s*no|kmc|mci)\b", 1.5, "prescriber"),
        ),
    ),
    _SubtypeSpec(
        category="discharge_summary",
        subtype="discharge_summary",
        rules=(
            _RulePattern(r"\b(?:discharge\s+summary|hospital\s+discharge|discharge\s+card|discharge\s+report)\b", 6.5, "discharge heading", True),
            _RulePattern(r"\b(?:date\s+of\s+admission|doa\b|admitted\s+on)\b", 3.0, "admission date"),
            _RulePattern(r"\b(?:date\s+of\s+discharge|dod\b|discharged\s+on|condition\s+at\s+discharge)\b", 3.0, "discharge date"),
            _RulePattern(r"\b(?:course\s+in\s+hospital|hospital\s+course|discharge\s+instructions|discharge\s+medication)\b", 2.5, "discharge section"),
        ),
    ),
    _SubtypeSpec(
        category="consultation_note",
        subtype="consultation_note",
        rules=(
            _RulePattern(r"\b(?:consultation\s+note|opd\s+note|clinical\s+note|progress\s+note|outpatient\s+summary|doctor\s+note)\b", 5.8, "consultation heading", True),
            _RulePattern(r"\b(?:chief\s+complaints?|history\s+of\s+present\s+illness|hpi|on\s+examination|o/e|physical\s+examination|plan\s*:)\b", 2.4, "SOAP/clinical sections"),
        ),
    ),
    _SubtypeSpec(
        category="operative_report",
        subtype="operative_report",
        rules=(
            _RulePattern(r"\b(?:operative\s+report|operation\s+note|surgical\s+report|procedure\s+note)\b", 6.5, "operative heading", True),
            _RulePattern(r"\b(?:pre[\s-]?operative\s+diagnosis|post[\s-]?operative\s+diagnosis|surgeon|anesthesia|anaesthesia|incision|hemostasis|closure)\b", 2.8, "operative sections"),
        ),
    ),
)


_NON_MEDICAL_RULES: tuple[tuple[str, str], ...] = (
    (
        r"\b(?:tax\s+invoice|shopping\s+bill|cash\s+memo|receipt\s+no|subtotal|gstin|sgst|cgst|thank\s+you\s+for\s+shopping|total\s+payable|amount\s+paid|order\s+summary)\b",
        "This appears to be a shopping bill, invoice, or receipt rather than a medical report.",
    ),
    (
        r"\b(?:aadhaar|unique\s+identification\s+authority|uidai|income\s+tax\s+department|permanent\s+account\s+number|pan\s+card|passport\s+no|voter\s+id|driving\s+licen[cs]e)\b",
        "This appears to be a government identity document (such as Aadhaar, PAN, passport, or ID card). MedGuard does not store or explain identity documents as medical reports.",
    ),
    (
        r"\b(?:bank\s+statement|account\s+statement|ifsc\s+code|closing\s+balance|opening\s+balance|upi\s+ref|debit\s+card|credit\s+card\s+statement)\b",
        "This appears to be a bank or financial statement rather than a medical report.",
    ),
    (
        r"\b(?:marksheet|marks\s+card|statement\s+of\s+marks|cgpa|sgpa|semester\s+exam|roll\s+no|university\s+examination|grade\s+sheet)\b",
        "This appears to be an academic marksheet or exam document rather than a medical report.",
    ),
    (
        r"\b(?:curriculum\s+vitae|resume|work\s+experience|educational\s+qualification|references\s+available\s+on\s+request|objective\s*:.*career|skills\s*:|linkedin\.com)\b",
        "This appears to be a resume or CV rather than a medical report.",
    ),
    (
        r"\b(?:assignment|homework|submitted\s+by|submitted\s+to|course\s+code|subject\s+code|semester|department\s+of\s+(?:computer|mechanical|civil|electrical|electronics|information)|lecture\s+notes|syllabus)\b",
        "This appears to be a college assignment or academic notes rather than a medical report.",
    ),
    (
        r"\b(?:question\s+paper|answer\s+any|max(?:imum)?\s+marks|time\s+allowed|part\s+-\s*[ab]|section\s+-\s*[ab]|attempt\s+all\s+questions|university\s+exam)\b",
        "This appears to be a question paper or exam document rather than a medical report.",
    ),
)


def _detect_non_medical_document(text: str) -> Optional[str]:
    for pat, reason in _NON_MEDICAL_RULES:
        hits = re.findall(pat, text, re.IGNORECASE)
        if len(hits) >= 2:
            return reason
        if len(hits) == 1 and re.search(
            r"\b(?:aadhaar|uidai|income\s+tax\s+department|permanent\s+account\s+number|bank\s+statement|marksheet|curriculum\s+vitae|tax\s+invoice|question\s+paper|course\s+code|submitted\s+by|submitted\s+to)\b",
            text,
            re.IGNORECASE,
        ):
            return reason
    return None


def _has_lab_table_pattern(text: str) -> bool:
    """Detect common numeric lab-report table lines (name + value + unit/range)."""
    matches = re.findall(
        r"^[A-Za-z][A-Za-z0-9\s/\-\(\)\.]{2,40}\s+\d+(?:\.\d+)?\s*(?:g/dL|mg/dL|mmol/L|mIU/L|IU/L|U/L|ng/mL|pg/mL|%|/uL|cells/uL|10\^)",
        text,
        re.IGNORECASE | re.MULTILINE,
    )
    return len(matches) >= 1


def _extract_heading_text(text: str) -> str:
    """Grab the top lines and uppercase/section-header lines to weight document titles."""
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    top = lines[:12]
    headers = [
        ln for ln in lines
        if len(ln) <= 80 and (ln.isupper() or ln.endswith(":"))
    ][:20]
    return "\n".join(top + headers)


def classify_medical_document(
    pages: list[OCRPageResult],
    *,
    filename: Optional[str] = None,
) -> ReportClassificationResult:
    """
    Classify an OCR-extracted document using layered rules, headings, structure,
    and terminology. Never forces unknown or ambiguous text into laboratory.
    """
    combined = "\n".join(p.text for p in pages if p.text and p.text.strip()).strip()
    if len(combined) < 12:
        return ReportClassificationResult(
            category="unknown",
            subtype="unknown",
            category_label=CATEGORY_DISPLAY_LABELS["unknown"],
            subtype_label=SUBTYPE_DISPLAY_LABELS["unknown"],
            confidence=0.0,
            classification_method="layered_rules_v1",
            needs_user_confirmation=True,
            ambiguity_reason="Too little readable text was extracted to identify the report type.",
            evidence=[],
            alternatives=[],
            document_status="uncertain",
        )

    headings = _extract_heading_text(combined)
    searchable = combined
    if filename:
        # Very light filename cue (only helps tie-breaking; never sole basis)
        fname_hint = re.sub(r"[_\-\.]+", " ", filename)
        headings = f"{headings}\n{fname_hint}"

    candidates: list[ClassificationCandidate] = []
    has_lab_table = _has_lab_table_pattern(combined)

    for spec in _SUBTYPE_SPECS:
        score = 0.0
        evidence: list[str] = []
        heading_hit = False

        for rule in spec.rules:
            in_body = bool(re.search(rule.pattern, searchable, re.IGNORECASE))
            in_heading = bool(re.search(rule.pattern, headings, re.IGNORECASE)) if rule.is_heading else False
            if in_heading:
                score += rule.weight * 1.25
                heading_hit = True
                evidence.append(f"heading: {rule.label}")
            elif in_body:
                score += rule.weight
                evidence.append(rule.label)

        if spec.category == "laboratory" and has_lab_table and score > 0:
            score += 1.5
            evidence.append("structured lab value table")

        if score <= 0:
            continue

        # Calibrated confidence score (conservative; requires strong evidence for high confidence)
        raw_conf = min(0.97, 1.0 - (1.0 / (1.0 + (score / 5.2))))
        if heading_hit and len(evidence) >= 2:
            raw_conf = min(0.98, raw_conf + 0.08)
        elif not heading_hit and score < 4.0:
            raw_conf = min(raw_conf, 0.52)

        candidates.append(
            ClassificationCandidate(
                category=spec.category,
                subtype=spec.subtype,
                score=round(score, 2),
                confidence=round(raw_conf, 2),
                evidence=evidence[:6],
            )
        )

    candidates.sort(key=lambda c: (c.score, c.confidence), reverse=True)
    best = candidates[0] if candidates else None

    # Reject clearly non-medical documents (bills, Aadhaar/ID, bank statements, marksheets, resumes, assignments, question papers)
    non_med_reason = _detect_non_medical_document(combined)
    if non_med_reason and (best is None or best.score < 8.0):
        return ReportClassificationResult(
            category="unknown",
            subtype="unknown",
            category_label=CATEGORY_DISPLAY_LABELS["unknown"],
            subtype_label=SUBTYPE_DISPLAY_LABELS["unknown"],
            confidence=0.05,
            classification_method="layered_rules_v1",
            needs_user_confirmation=True,
            ambiguity_reason=non_med_reason,
            evidence=["non-medical document indicators"],
            alternatives=[],
            document_status="non_medical",
        )

    if not candidates:
        return ReportClassificationResult(
            category="unknown",
            subtype="unknown",
            category_label=CATEGORY_DISPLAY_LABELS["unknown"],
            subtype_label=SUBTYPE_DISPLAY_LABELS["unknown"],
            confidence=0.1,
            classification_method="layered_rules_v1",
            needs_user_confirmation=True,
            ambiguity_reason="Document text did not match any known medical report category.",
            evidence=[],
            alternatives=[],
            document_status="uncertain",
        )

    assert best is not None
    alternatives = candidates[1:4]

    # Minimum score gate so stray medical words in non-medical docs stay `unknown`
    if best.score < 3.2:
        return ReportClassificationResult(
            category="unknown",
            subtype="unknown",
            category_label=CATEGORY_DISPLAY_LABELS["unknown"],
            subtype_label=SUBTYPE_DISPLAY_LABELS["unknown"],
            confidence=min(best.confidence, 0.35),
            classification_method="layered_rules_v1",
            needs_user_confirmation=True,
            ambiguity_reason="Document contains insufficient medical structure to classify reliably. Please select the report type.",
            evidence=best.evidence,
            alternatives=candidates[:3],
            document_status="uncertain",
        )

    needs_confirm = best.confidence < LOW_CONFIDENCE_THRESHOLD
    ambiguity_reason: Optional[str] = None
    if needs_confirm:
        ambiguity_reason = "Classification confidence is below the automatic threshold. Please confirm the report type."
    elif alternatives:
        runner_up = alternatives[0]
        if runner_up.category != best.category and (best.confidence - runner_up.confidence) <= AMBIGUITY_MARGIN:
            needs_confirm = True
            ambiguity_reason = (
                f"Multiple report categories appear possible ({CATEGORY_DISPLAY_LABELS[best.category]} "
                f"vs {CATEGORY_DISPLAY_LABELS[runner_up.category]}). Please confirm the report type."
            )

    return ReportClassificationResult(
        category=best.category,
        subtype=best.subtype,
        category_label=CATEGORY_DISPLAY_LABELS.get(best.category, best.category),
        subtype_label=SUBTYPE_DISPLAY_LABELS.get(best.subtype, best.subtype),
        confidence=best.confidence,
        classification_method="layered_rules_v1",
        needs_user_confirmation=needs_confirm,
        ambiguity_reason=ambiguity_reason,
        evidence=best.evidence,
        alternatives=alternatives,
    )


def validate_category_and_subtype(category: str, subtype: Optional[str] = None) -> tuple[str, str]:
    """Validate a patient-selected report category and optional subtype."""
    norm_cat = (category or "").strip().lower()
    if norm_cat not in SUPPORTED_CATEGORIES:
        raise ValueError(f"Unsupported report category: {category}")
    allowed_subs = SUPPORTED_SUBTYPES_BY_CATEGORY[norm_cat]
    norm_sub = (subtype or "").strip().lower()
    if not norm_sub:
        norm_sub = allowed_subs[0]
    if norm_sub not in allowed_subs:
        norm_sub = allowed_subs[-1]
    return norm_cat, norm_sub
