"""
Comprehensive tests for MedGuard AI Universal Medical Report Classification,
Extraction, OCR Preprocessing, Multi-Page PDFs, and Follow-Up Extraction.

Uses clearly labelled synthetic test fixtures (no real patient records).
"""

from pathlib import Path

import cv2
import numpy as np
import pymupdf
import pytest
from fastapi.testclient import TestClient

from app.ai.followup_extractor import extract_followup_instructions
from app.ai import ocr_engine
from app.ai.ocr_engine import OCRPageResult, extract_document_pages
from app.ai.parameter_extractor import extract_medical_parameters
from app.ai.preprocessing import preprocess_image_for_ocr, rotate_image_by_angle
from app.ai.report_classifier import classify_medical_document, validate_category_and_subtype
from app.ai.type_specific_extractors import extract_structured_document
from app.main import app


def _page(text: str, page_number: int = 1, confidence: float = 95.0) -> OCRPageResult:
    return OCRPageResult(
        page_number=page_number,
        source_mode="pdf_embedded_text",
        text=text,
        confidence=confidence,
    )


# 1. CBC report
def test_01_cbc_report():
    text = """COMPLETE BLOOD COUNT (CBC)
Sample Date: 12-12-2026
Hemoglobin    11.2 g/dL   12.0 - 16.0
WBC Count     7200 /uL    4000 - 11000
RBC Count     4.1 10^6/uL 4.2 - 5.4
Platelet Count 240 10^3/uL 150 - 450
MCV 84 fL
"""
    cls = classify_medical_document([_page(text)])
    assert cls.category == "laboratory"
    assert cls.subtype == "cbc"
    assert cls.confidence >= 0.75
    parsed = extract_medical_parameters([_page(text)])
    names = {p.test_name for p in parsed.parameters}
    assert "Hemoglobin" in names


# 2. Blood glucose report
def test_02_blood_glucose_report():
    text = """BLOOD GLUCOSE & DIABETES PANEL
Report Date: 14-12-2026
Fasting Blood Glucose 132 mg/dL 70 - 100
HbA1c 6.8 % 4.0 - 5.6
PPBS 188 mg/dL < 140
"""
    cls = classify_medical_document([_page(text)])
    assert cls.category == "laboratory"
    assert cls.subtype == "blood_glucose"
    parsed = extract_medical_parameters([_page(text)])
    assert any(p.test_name == "HbA1c" for p in parsed.parameters)


# 3. Thyroid report
def test_03_thyroid_report():
    text = """THYROID PROFILE (TFT)
Collection Date: 10-12-2026
TSH 7.8 mIU/L 0.4 - 4.0
Free T4 0.9 ng/dL 0.8 - 1.8
Total T3 98 ng/dL 80 - 200
"""
    cls = classify_medical_document([_page(text)])
    assert cls.category == "laboratory"
    assert cls.subtype == "thyroid_profile"
    parsed = extract_medical_parameters([_page(text)])
    assert any(p.test_name == "TSH" for p in parsed.parameters)


def test_extracts_value_unit_and_printed_range_from_separate_lines():
    page = _page("CBC\nHemoglobin\n13.2\ng/dL\n12.0 - 16.0")

    parsed = extract_medical_parameters([page])

    assert len(parsed.parameters) == 1
    result = parsed.parameters[0]
    assert result.numerical_value == 13.2
    assert result.unit == "g/dL"
    assert result.reference_range_text == "12.0 - 16.0"
    assert not result.needs_manual_confirmation


def test_extracts_separate_percent_unit_and_printed_range():
    parsed = extract_medical_parameters(
        [_page("Glucose Panel\nHbA1c\n6.5\n%\n4.0 - 5.6")]
    )

    assert len(parsed.parameters) == 1
    result = parsed.parameters[0]
    assert result.numerical_value == 6.5
    assert result.unit == "%"
    assert result.reference_range_text == "4.0 - 5.6"


@pytest.mark.parametrize(
    ("text", "expected_name", "expected_value", "expected_unit", "expected_range"),
    [
        (
            "CBC\nHemoglobin\ng/dL\n13.2\n12.0 - 16.0",
            "Hemoglobin",
            13.2,
            "g/dL",
            "12.0 - 16.0",
        ),
        (
            "CBC\nHemoglobin\n13.2\n12.0 - 16.0 g/dL",
            "Hemoglobin",
            13.2,
            "g/dL",
            "12.0 - 16.0",
        ),
        (
            "CBC\nWBC\n10^3/ul\n7.2\n4.0 - 11.0",
            "WBC",
            7.2,
            "10^3/ul",
            "4.0 - 11.0",
        ),
    ],
)
def test_extracts_value_when_unit_is_printed_before_it(
    text, expected_name, expected_value, expected_unit, expected_range
):
    parsed = extract_medical_parameters([_page(text)])

    assert len(parsed.parameters) == 1
    result = parsed.parameters[0]
    assert result.test_name == expected_name
    assert result.numerical_value == expected_value
    assert result.unit == expected_unit
    assert result.reference_range_text == expected_range
    assert not result.needs_manual_confirmation


def test_short_embedded_pdf_text_does_not_require_ocr(tmp_path: Path, monkeypatch):
    pdf_path = tmp_path / "short_embedded_text.pdf"
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((40, 50), "Hb 9.0")
    doc.save(str(pdf_path))
    doc.close()
    monkeypatch.setattr(ocr_engine, "resolve_tesseract_binary", lambda: None)

    result = extract_document_pages(file_path=pdf_path, mime_type="application/pdf")

    assert result.pages[0].source_mode == "pdf_embedded_text"
    assert result.pages[0].text == "Hb 9.0"


def test_retains_readable_value_without_unit_for_manual_confirmation():
    parsed = extract_medical_parameters([_page("Glucose Panel\nHbA1c 5.8")])

    assert len(parsed.parameters) == 1
    result = parsed.parameters[0]
    assert result.numerical_value == 5.8
    assert result.unit is None
    assert result.needs_manual_confirmation


def test_readable_duplicate_replaces_unreadable_value_without_auto_confirming_unreadable():
    parsed = extract_medical_parameters(
        [_page("CBC\nHemoglobin:\nUNREADABLE\nHemoglobin 13.2 g/dL 12.0 - 16.0")]
    )

    assert len(parsed.parameters) == 1
    result = parsed.parameters[0]
    assert result.numerical_value == 13.2
    assert result.reference_range_text == "12.0 - 16.0"
    assert not result.needs_manual_confirmation

    unreadable = extract_medical_parameters([_page("CBC\nHemoglobin:\nUNREADABLE")])
    assert len(unreadable.parameters) == 1
    assert unreadable.parameters[0].numerical_value is None
    assert unreadable.parameters[0].needs_manual_confirmation


# 4. CT scan report
def test_04_ct_scan_report():
    text = """DEPARTMENT OF RADIOLOGY
CT SCAN OF BRAIN (NCCT)
Exam Date: 15-12-2026
Clinical Indication: Persistent headache for 5 days.
Protocol: Axial sections obtained from skull base to vertex without IV contrast.
Findings: Normal cerebral parenchyma. No acute hemorrhage or midline shift.
Impression: Unremarkable non-contrast CT brain study.
Recommendations: Correlate clinically and follow up with neurologist in 2 weeks.
"""
    pages = [_page(text)]
    cls = classify_medical_document(pages)
    assert cls.category == "radiology"
    assert cls.subtype == "ct_scan"
    doc = extract_structured_document(category=cls.category, subtype=cls.subtype, pages=pages)
    assert doc.sections["imaging_modality"] is not None
    assert "headache" in doc.sections["clinical_indication"].lower()
    assert "hemorrhage" in doc.sections["findings"].lower()
    assert "unremarkable" in doc.sections["impression"].lower()
    assert doc.sections["recommendations"] is not None
    followups = extract_followup_instructions(text)
    assert len(followups) >= 1


# 5. MRI report
def test_05_mri_report():
    text = """MRI LUMBAR SPINE
Date: 11-12-2026
Clinical Indication: Lower back pain radiating to left leg.
Technique: T1W, T2W, and STIR sagittal and axial sequences performed.
Findings: Mild disc bulge at L4-L5 with no significant hyperintense cord lesion.
Impression: Mild lumbar spondylotic changes.
Advice: Follow up MRI advised if symptoms worsen.
"""
    pages = [_page(text)]
    cls = classify_medical_document(pages)
    assert cls.category == "radiology"
    assert cls.subtype == "mri"
    doc = extract_structured_document(category=cls.category, subtype=cls.subtype, pages=pages)
    assert "disc bulge" in doc.sections["findings"].lower()
    assert "spondylotic" in doc.sections["impression"].lower()


# 6. X-ray report
def test_06_xray_report():
    text = """CHEST X-RAY (PA VIEW)
Exam Date: 09-12-2026
Findings: Lung fields are clear. Costophrenic angles are sharp. Cardiothoracic ratio is normal.
Impression: Normal chest radiograph.
"""
    pages = [_page(text)]
    cls = classify_medical_document(pages)
    assert cls.category == "radiology"
    assert cls.subtype == "xray"
    doc = extract_structured_document(category=cls.category, subtype=cls.subtype, pages=pages)
    assert "lung fields" in doc.sections["findings"].lower()


# 7. Ultrasound report
def test_07_ultrasound_report():
    text = """ULTRASOUND ABDOMEN AND PELVIS (USG)
Date: 08-12-2026
Findings: Liver shows normal size and echotexture. No focal hypoechoic lesion. Gallbladder normal.
Impression: Normal abdominal sonography.
Recommendations: Repeat ultrasound after 6 months if advised.
"""
    pages = [_page(text)]
    cls = classify_medical_document(pages)
    assert cls.category == "radiology"
    assert cls.subtype == "ultrasound"
    doc = extract_structured_document(category=cls.category, subtype=cls.subtype, pages=pages)
    assert "echotexture" in doc.sections["findings"].lower()
    assert "sonography" in doc.sections["impression"].lower()


# 8. ECG report
def test_08_ecg_report():
    text = """12-LEAD ECG REPORT
Date: 13-12-2026
Rhythm: Normal sinus rhythm
Heart Rate: 76 bpm
PR Interval: 160 ms
QRS Duration: 88 ms
QTc: 410 ms
Interpretation: Normal sinus rhythm without acute ST-segment changes.
"""
    pages = [_page(text)]
    cls = classify_medical_document(pages)
    assert cls.category == "cardiology"
    assert cls.subtype == "ecg"
    doc = extract_structured_document(category=cls.category, subtype=cls.subtype, pages=pages)
    assert doc.sections["rhythm"] == "Normal sinus rhythm"
    assert any(m["name"] == "Heart Rate" and m["value"] == "76" for m in doc.sections["measurements"])
    assert any("waveform" in w.lower() for w in doc.warnings)


# 9. Biopsy / pathology report
def test_09_biopsy_pathology_report():
    text = """HISTOPATHOLOGY & BIOPSY REPORT
Specimen Type: Gastric mucosal biopsy
Collection Date: 05-12-2026
Gross Description: Two tan-white soft tissue bits measuring 0.3 cm each.
Microscopic Description: Sections studied show gastric mucosa with mild chronic inflammation. No malignancy seen.
Diagnosis: Mild chronic gastritis.
Comments: Correlate clinically and follow up with gastroenterology.
"""
    pages = [_page(text)]
    cls = classify_medical_document(pages)
    assert cls.category == "pathology"
    assert cls.subtype in {"biopsy", "histopathology"}
    doc = extract_structured_document(category=cls.category, subtype=cls.subtype, pages=pages)
    assert "gastric" in doc.sections["specimen_type"].lower()
    assert "tan-white" in doc.sections["gross_description"].lower()
    assert "gastritis" in doc.sections["diagnosis_impression"].lower()


# 10. Prescription
def test_10_prescription():
    text = """PRESCRIPTION
Dr. Ramesh Rao   Reg. No: KMC-12345
Date: 18-12-2026
Rx:
1. Tab. Metformin 500 mg once daily after food
2. Tab. Pantoprazole 40 mg before breakfast
"""
    pages = [_page(text)]
    cls = classify_medical_document(pages)
    assert cls.category == "prescription"
    doc = extract_structured_document(category=cls.category, subtype=cls.subtype, pages=pages)
    assert len(doc.sections["medications_as_printed"]) == 2
    assert any("pharmacist" in w.lower() for w in doc.warnings)


# 11. Discharge summary
def test_11_discharge_summary():
    text = """HOSPITAL DISCHARGE SUMMARY
Date of Admission: 01-12-2026
Date of Discharge: 04-12-2026
Clinical History: Admitted with fever and dehydration.
Final Diagnosis: Acute viral gastroenteritis.
Procedures: IV fluids and supportive hospital course.
Discharge Instructions: Maintain oral hydration and soft diet.
Follow-up: Review in OPD after 7 days with Dr. Anita Sharma.
"""
    pages = [_page(text)]
    cls = classify_medical_document(pages)
    assert cls.category == "discharge_summary"
    doc = extract_structured_document(category=cls.category, subtype=cls.subtype, pages=pages)
    assert doc.sections["admission_date"] == "01-12-2026"
    assert doc.sections["discharge_date"] == "04-12-2026"
    assert "gastroenteritis" in doc.sections["diagnosis_as_documented"].lower()
    followups = extract_followup_instructions(text)
    assert len(followups) >= 1


# 12. Unknown document
def test_12_unknown_document():
    text = "Invoice #99421 for office chairs and desk lamps. Subtotal Rs. 4500. Thank you for shopping."
    pages = [_page(text)]
    cls = classify_medical_document(pages)
    assert cls.category == "unknown"
    assert cls.needs_user_confirmation is True
    assert "bill" in (cls.ambiguity_reason or "").lower() or "receipt" in (cls.ambiguity_reason or "").lower()
    doc = extract_structured_document(category=cls.category, subtype=cls.subtype, pages=pages)
    assert doc.category == "unknown"
    assert "report_category" in doc.uncertain_fields


def test_12b_identity_document_rejected():
    text = "Unique Identification Authority of India. Aadhaar Card. Permanent Account Number."
    cls = classify_medical_document([_page(text)])
    assert cls.category == "unknown"
    assert cls.needs_user_confirmation is True
    assert "identity" in (cls.ambiguity_reason or "").lower()


# 13. Poor-quality image preprocessing detection
def test_13_poor_quality_image_flagged():
    # Uniform flat low-contrast gray image (zero sharpness)
    low_q = np.full((600, 800, 3), 128, dtype=np.uint8)
    _, metrics = preprocess_image_for_ocr(low_q, enable_perspective=False)
    assert metrics.is_low_quality is True


# 14. Rotated photograph helper
def test_14_rotated_image_helper():
    img = np.zeros((200, 400, 3), dtype=np.uint8)
    rotated = rotate_image_by_angle(img, 90)
    assert rotated.shape[:2] == (400, 200)
    rotated_back = rotate_image_by_angle(rotated, 270)
    assert rotated_back.shape[:2] == (200, 400)


# 15. Multi-page PDF extraction & classification
def test_15_multipage_pdf_extraction(tmp_path: Path):
    pdf_path = tmp_path / "synthetic_multipage_ct.pdf"
    doc = pymupdf.open()
    p1 = doc.new_page()
    p1.insert_text(
        (50, 72),
        "DEPARTMENT OF RADIOLOGY\nCT SCAN OF CHEST\nExam Date: 16-12-2026\n"
        "Clinical Indication: Chronic cough evaluation.\n",
    )
    p2 = doc.new_page()
    p2.insert_text(
        (50, 72),
        "Findings: No focal consolidation or pleural effusion.\n"
        "Impression: Normal CT chest study.\nRecommendations: Follow up after 4 weeks.",
    )
    doc.save(str(pdf_path))
    doc.close()

    ocr_res = extract_document_pages(file_path=pdf_path, mime_type="application/pdf")
    assert ocr_res.page_count == 2
    cls = classify_medical_document(ocr_res.pages)
    assert cls.category == "radiology"
    assert cls.subtype == "ct_scan"
    extracted = extract_structured_document(category=cls.category, subtype=cls.subtype, pages=ocr_res.pages)
    assert extracted.source_pages == [1, 2]
    assert "consolidation" in extracted.sections["findings"].lower()


def test_validate_category_and_subtype_and_auth_guard():
    cat, sub = validate_category_and_subtype("radiology", "mri")
    assert (cat, sub) == ("radiology", "mri")
    with pytest.raises(ValueError):
        validate_category_and_subtype("astrology_chart")

    client = TestClient(app)
    resp = client.post(
        "/api/reports/00000000-0000-0000-0000-000000000001/classification",
        json={"category": "radiology", "subtype": "ct_scan"},
    )
    assert resp.status_code == 401
