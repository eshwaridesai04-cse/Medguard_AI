from datetime import datetime, timezone

from app.ai.ocr_engine import OCRPageResult
from app.ai.parameter_extractor import extract_medical_parameters


def _extract_date(text: str) -> datetime | None:
    page = OCRPageResult(
        page_number=1,
        source_mode="text_layer",
        text=text,
        confidence=99,
        low_quality_image=False,
    )
    return extract_medical_parameters([page]).measured_at


def test_uses_labeled_examination_dates_from_uploaded_reports():
    previous = _extract_date(
        "Date of Examination: 20 November 2026\nHemoglobin 9.0 g/dL 12.0 - 16.0"
    )
    current = _extract_date(
        "Exam Date: 20th December, 2026\nHemoglobin 10.1 g/dL 12.0 - 16.0"
    )

    assert previous == datetime(2026, 11, 20, tzinfo=timezone.utc)
    assert current == datetime(2026, 12, 20, tzinfo=timezone.utc)


def test_does_not_use_an_unlabeled_patient_date_as_examination_date():
    assert _extract_date(
        "Date of Birth: 03/05/1980\nHemoglobin 9.0 g/dL 12.0 - 16.0"
    ) is None
