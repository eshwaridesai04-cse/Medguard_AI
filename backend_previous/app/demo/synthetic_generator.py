import json
from pathlib import Path
from typing import Any

import pymupdf
from PIL import Image, ImageDraw, ImageFont
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.report import TrustedLabRecord


SYNTHETIC_TEMPLATES = [
    {
        "filename": "synthetic_report_jan_2026.pdf",
        "format": "pdf",
        "title": "Synthetic Baseline Lab Report (Jan 2026 - Trusted Registry Match)",
        "record_code": "SYNTH-LAB-2026-001",
        "lab_name": "MedGuard Synthetic Reference Diagnostics",
        "patient_name": "Aarav Sharma",
        "report_date": "2026-01-15",
        "rows": [
            ("Hemoglobin", "13.4", "g/dL", "12.0 - 16.5", "Normal"),
            ("WBC Count", "7200", "cells/uL", "4000 - 11000", "Normal"),
            ("Platelet Count", "245", "x10^3/uL", "150 - 450", "Normal"),
            ("Fasting Blood Glucose", "94", "mg/dL", "70 - 99", "Normal"),
            ("HbA1c", "5.4", "%", "4.0 - 5.6", "Normal"),
            ("Total Cholesterol", "188", "mg/dL", "125 - 200", "Normal"),
            ("LDL Cholesterol", "96", "mg/dL", "0 - 100", "Normal"),
            ("HDL Cholesterol", "48", "mg/dL", "40 - 80", "Normal"),
            ("Serum Creatinine", "0.9", "mg/dL", "0.6 - 1.3", "Normal"),
            ("TSH", "2.6", "mIU/L", "0.4 - 4.5", "Normal"),
        ],
        "trusted_params": {
            "HEMOGLOBIN": 13.4,
            "WBC": 7200.0,
            "PLATELETS": 245.0,
            "GLUCOSE_FASTING": 94.0,
            "HBA1C": 5.4,
            "TOTAL_CHOLESTEROL": 188.0,
            "LDL": 96.0,
            "HDL": 48.0,
            "CREATININE": 0.9,
            "TSH": 2.6,
        },
    },
    {
        "filename": "synthetic_report_mar_2026.pdf",
        "format": "pdf",
        "title": "Synthetic Follow-Up Lab Report (Mar 2026 - Longitudinal Tracking)",
        "record_code": "SYNTH-LAB-2026-002",
        "lab_name": "MedGuard Synthetic Reference Diagnostics",
        "patient_name": "Aarav Sharma",
        "report_date": "2026-03-20",
        "rows": [
            ("Hemoglobin", "11.6", "g/dL", "12.0 - 16.5", "Low"),
            ("WBC Count", "8100", "cells/uL", "4000 - 11000", "Normal"),
            ("Platelet Count", "230", "x10^3/uL", "150 - 450", "Normal"),
            ("Fasting Blood Glucose", "114", "mg/dL", "70 - 99", "High"),
            ("HbA1c", "5.9", "%", "4.0 - 5.6", "High"),
            ("Total Cholesterol", "212", "mg/dL", "125 - 200", "High"),
            ("LDL Cholesterol", "118", "mg/dL", "0 - 100", "High"),
            ("HDL Cholesterol", "46", "mg/dL", "40 - 80", "Normal"),
            ("Serum Creatinine", "0.95", "mg/dL", "0.6 - 1.3", "Normal"),
            ("TSH", "3.1", "mIU/L", "0.4 - 4.5", "Normal"),
        ],
        "trusted_params": {
            "HEMOGLOBIN": 11.6,
            "WBC": 8100.0,
            "PLATELETS": 230.0,
            "GLUCOSE_FASTING": 114.0,
            "HBA1C": 5.9,
            "TOTAL_CHOLESTEROL": 212.0,
            "LDL": 118.0,
            "HDL": 46.0,
            "CREATININE": 0.95,
            "TSH": 3.1,
        },
    },
    {
        "filename": "synthetic_report_scan_apr_2026.png",
        "format": "png",
        "title": "Synthetic Scanned Image Report (Apr 2026 - PNG for OCR)",
        "record_code": "SYNTH-LAB-2026-003",
        "lab_name": "MedGuard Synthetic Reference Diagnostics",
        "patient_name": "Aarav Sharma",
        "report_date": "2026-04-18",
        "rows": [
            ("Hemoglobin", "12.5", "g/dL", "12.0 - 16.5", "Normal"),
            ("Fasting Blood Glucose", "102", "mg/dL", "70 - 99", "High"),
            ("HbA1c", "5.6", "%", "4.0 - 5.6", "Normal"),
            ("Total Cholesterol", "195", "mg/dL", "125 - 200", "Normal"),
            ("Serum Creatinine", "0.9", "mg/dL", "0.6 - 1.3", "Normal"),
        ],
        "trusted_params": None,
    },
    {
        "filename": "synthetic_inconsistent_sample.pdf",
        "format": "pdf",
        "title": "Synthetic Verification Test Report (Intentional Flag Mismatch)",
        "record_code": "SYNTH-LAB-2026-001",  # Intentionally differs from trusted 001 values
        "lab_name": "MedGuard Synthetic Reference Diagnostics",
        "patient_name": "Aarav Sharma",
        "report_date": "2026-02-10",
        "rows": [
            ("Hemoglobin", "15.8", "g/dL", "12.0 - 16.5", "Low"),  # Printed Low when actually Normal + differs from 001
            ("Fasting Blood Glucose", "88", "mg/dL", "70 - 99", "Normal"),
        ],
        "trusted_params": None,
    },
]


def _render_pdf(path: Path, spec: dict[str, Any]) -> None:
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    y = 48

    page.insert_text((48, y), spec["lab_name"], fontsize=15, fontname="helv")
    y += 22
    page.insert_text(
        (48, y),
        "SYNTHETIC SAMPLE REPORT (FOR DEMONSTRATION & TESTING ONLY)",
        fontsize=10,
        fontname="helv",
        color=(0.75, 0.15, 0.15),
    )
    y += 24
    page.insert_text((48, y), f"Patient Name: {spec['patient_name']}", fontsize=11, fontname="helv")
    y += 18
    page.insert_text((48, y), f"Report Date: {spec['report_date']}", fontsize=11, fontname="helv")
    y += 18
    page.insert_text((48, y), f"Report ID: {spec['record_code']}", fontsize=11, fontname="helv")
    y += 28
    page.insert_text(
        (48, y),
        "Test Parameter                Result      Unit        Reference Range    Flag",
        fontsize=10,
        fontname="cour",
    )
    y += 16
    page.draw_line((48, y - 4), (545, y - 4))
    y += 12

    for name, val, unit, ref_range, flag in spec["rows"]:
        line = f"{name:<28}  {val:<10}  {unit:<10}  {ref_range:<17}  {flag}"
        page.insert_text((48, y), line, fontsize=10, fontname="cour")
        y += 20

    doc.save(str(path))
    doc.close()


def _render_png(path: Path, spec: dict[str, Any]) -> None:
    img = Image.new("RGB", (1240, 1400), color=(252, 253, 255))
    draw = ImageDraw.Draw(img)
    font_lg = ImageFont.load_default(size=32)
    font_md = ImageFont.load_default(size=22)
    font_sm = ImageFont.load_default(size=20)

    y = 50
    draw.text((60, y), spec["lab_name"], fill=(15, 23, 42), font=font_lg)
    y += 48
    draw.text((60, y), "SYNTHETIC SAMPLE REPORT (FOR DEMONSTRATION ONLY)", fill=(185, 28, 28), font=font_sm)
    y += 44
    draw.text((60, y), f"Patient Name: {spec['patient_name']}", fill=(30, 41, 59), font=font_md)
    y += 34
    draw.text((60, y), f"Report Date: {spec['report_date']}", fill=(30, 41, 59), font=font_md)
    y += 34
    draw.text((60, y), f"Report ID: {spec['record_code']}", fill=(30, 41, 59), font=font_md)
    y += 50
    draw.line([(60, y), (1180, y)], fill=(100, 116, 139), width=2)
    y += 24
    for name, val, unit, ref_range, flag in spec["rows"]:
        line = f"{name}   {val} {unit}   {ref_range}   {flag}"
        draw.text((60, y), line, fill=(15, 23, 42), font=font_md)
        y += 40

    img.save(str(path), format="PNG")


def ensure_synthetic_assets_and_trusted_records(db: Session) -> list[dict[str, str]]:
    """Generate synthetic demonstration reports on disk and seed TrustedLabRecord entries."""
    settings = get_settings()
    out_dir = Path(settings.SYNTHETIC_DIR)
    out_dir.mkdir(parents=True, exist_ok=True)

    catalog: list[dict[str, str]] = []
    for spec in SYNTHETIC_TEMPLATES:
        target = out_dir / spec["filename"]
        if not target.exists():
            if spec["format"] == "pdf":
                _render_pdf(target, spec)
            else:
                _render_png(target, spec)

        if spec["trusted_params"] is not None:
            existing = (
                db.query(TrustedLabRecord)
                .filter(TrustedLabRecord.record_code == spec["record_code"])
                .first()
            )
            if not existing:
                db.add(
                    TrustedLabRecord(
                        record_code=spec["record_code"],
                        lab_name=spec["lab_name"],
                        patient_name=spec["patient_name"],
                        report_date=spec["report_date"],
                        parameters_json=json.dumps(spec["trusted_params"]),
                        is_synthetic=True,
                    )
                )
                db.commit()

        catalog.append(
            {
                "filename": spec["filename"],
                "format": spec["format"],
                "title": spec["title"],
                "record_code": spec["record_code"],
                "report_date": spec["report_date"],
            }
        )
    return catalog
