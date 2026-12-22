"""
Phase 7 & Phase 12 Regression, Classification, Persistence, and Tracking Integration Tests.
"""

from __future__ import annotations

import uuid

import pymupdf
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.ai.ocr_engine import OCRPageResult
from app.ai.report_classifier import (
    NON_MEDICAL_REJECTION_MESSAGE,
    UNCERTAIN_DOCUMENT_MESSAGE,
    classify_medical_document,
)
from app.core.security import decode_access_token
from app.database.connection import get_db, set_rls_user_context
from app.main import app
from app.models.explanation import ReportExplanation
from app.models.measurement import Measurement
from tests.test_phase8_multilingual_explanation import (  # noqa: F401
    _make_printed_pdf,
    client_env,
    pg_phase8_env,
)


def _register_and_login(client: TestClient, email: str, full_name: str) -> str:
    res = client.post(
        "/api/auth/register",
        json={
            "email": email,
            "password": "StrongPassword#2026!",
            "full_name": full_name,
            "preferred_language": "en",
        },
    )
    assert res.status_code == 201, res.text
    login = client.post(
        "/api/auth/login",
        json={"email": email, "password": "StrongPassword#2026!"},
    )
    assert login.status_code == 200, login.text
    return login.json()["access_token"]


# ---------------------------------------------------------------------------
# Phase 12A: Medical vs Non-Medical Document Classification Tests
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "text,expected_category",
    [
        (
            "THYROID PROFILE\nTSH 12.5 mIU/L 0.4 - 4.0\nT3 90 ng/dL 80 - 200\nFree T4 0.70 ng/dL 0.8 - 1.8",
            "laboratory",
        ),
        (
            "COMPLETE BLOOD COUNT (CBC)\nHemoglobin 13.4 g/dL 12.0 - 16.0\nWBC 7200 /uL 4000 - 11000\nPlatelets 240000 /uL",
            "laboratory",
        ),
        (
            "DIABETES PANEL\nFasting Blood Glucose 142 mg/dL 70 - 100\nHbA1c 7.4 % 4.0 - 5.6",
            "laboratory",
        ),
        (
            "LIVER FUNCTION TEST (LFT)\nALT (SGPT) 68 U/L 7 - 56\nAST (SGOT) 54 U/L 10 - 40\nTotal Bilirubin 1.1 mg/dL",
            "laboratory",
        ),
        (
            "KIDNEY FUNCTION TEST (KFT)\nSerum Creatinine 1.6 mg/dL 0.7 - 1.3\nBlood Urea 48 mg/dL",
            "laboratory",
        ),
        (
            "CT SCAN PARANASAL SINUSES\nClinical Indication: Sinusitis\nFindings: Mucosal thickening.\nImpression: Mild sinusitis.",
            "radiology",
        ),
        (
            "12-LEAD ECG REPORT\nHeart Rate: 76 bpm\nSinus rhythm, normal PR and QRS intervals.\nImpression: Normal ECG.",
            "cardiology",
        ),
        (
            "PRESCRIPTION\nRx\nTab Paracetamol 500 mg 1 tab twice daily for 3 days\nDoctor Signature",
            "prescription",
        ),
    ],
)
def test_supported_medical_documents_classified(text: str, expected_category: str):
    cls_res = classify_medical_document([OCRPageResult(1, "pdf_embedded_text", text, 98.0)])
    assert cls_res.category == expected_category
    assert cls_res.document_status == "supported"


@pytest.mark.parametrize(
    "text",
    [
        "COLLEGE ASSIGNMENT\nCourse Code: CS401\nSubmitted by: Student Name\nSubmitted to: Prof. Sharma\nDepartment of Computer Science",
        "CURRICULUM VITAE\nRESUME\nWork Experience: Software Engineer\nEducational Qualification: B.Tech\nSkills: Python, SQL",
        "TAX INVOICE\nReceipt No: INV-2026-99\nGSTIN: 29ABCDE1234F1Z5\nSubtotal: 450.00\nTotal Payable: 500.00",
        "BANK STATEMENT\nAccount Statement\nIFSC Code: SBIN0001234\nOpening Balance: 10000\nClosing Balance: 8500",
        "QUESTION PAPER\nUniversity Exam\nTime Allowed: 3 Hours\nMaximum Marks: 100\nSection - A\nAnswer any five questions",
    ],
)
def test_non_medical_documents_rejected(text: str):
    cls_res = classify_medical_document([OCRPageResult(1, "pdf_embedded_text", text, 98.0)])
    assert cls_res.category == "unknown"
    assert cls_res.document_status == "non_medical"


def test_ambiguous_short_document_marked_uncertain():
    cls_res = classify_medical_document(
        [OCRPageResult(1, "pdf_embedded_text", "Hello world this is a random note without structure.", 98.0)]
    )
    assert cls_res.category == "unknown"
    assert cls_res.document_status == "uncertain"


# ---------------------------------------------------------------------------
# Phase 7, 8, 9, 10, 11, 12B/C/D/E: End-to-End Thyroid Regression & Persistence
# ---------------------------------------------------------------------------


def test_two_thyroid_reports_e2e_explanation_persistence_rls_and_tracking(client_env):
    with TestClient(app) as client:
        tok_a = _register_and_login(client, "thyroid_reg_a@example.com", "Patient A")
        tok_b = _register_and_login(client, "thyroid_reg_b@example.com", "Patient B")
        h_a = {"Authorization": f"Bearer {tok_a}"}
        h_b = {"Authorization": f"Bearer {tok_b}"}

        pdf_1 = _make_printed_pdf([[
            "THYROID FUNCTION TEST REPORT",
            "Date of Examination: 21 December 2026",
            "Diagnosis: Primary Hypothyroidism",
            "Chief Complaints: Persistent tiredness, weight gain, sensitivity to cold",
            "TSH 12.5 mIU/L 0.4 - 4.0 mIU/L",
            "T3 90 ng/dL 80 - 200 ng/dL",
            "Total T4 5.0 µg/dL 5.0 - 12.0 µg/dL",
            "Free T4 0.70 ng/dL 0.8 - 1.8 ng/dL",
            "Follow-up: Repeat thyroid profile in 6-8 weeks.",
        ]])
        pdf_2 = _make_printed_pdf([[
            "THYROID FUNCTION TEST REPORT",
            "Date of Examination: 22 December 2026",
            "Diagnosis: Primary Hypothyroidism",
            "TSH 11.8 mIU/L 0.4 - 4.0 mIU/L",
            "T3 92 ng/dL 80 - 200 ng/dL",
            "Total T4 5.2 µg/dL 5.0 - 12.0 µg/dL",
            "Free T4 0.75 ng/dL 0.8 - 1.8 ng/dL",
        ]])
        non_med_pdf = _make_printed_pdf([[
            "TAX INVOICE",
            "Receipt No: 12345",
            "GSTIN: 29ABCDE1234F1Z5",
            "Total Payable: 1200.00",
        ]])

        # Upload and process Report 1 & Report 2
        r1_id = client.post("/api/reports/upload", headers=h_a, files={"file": ("t1.pdf", pdf_1, "application/pdf")}).json()["id"]
        r2_id = client.post("/api/reports/upload", headers=h_a, files={"file": ("t2.pdf", pdf_2, "application/pdf")}).json()["id"]
        nm_id = client.post("/api/reports/upload", headers=h_a, files={"file": ("bill.pdf", non_med_pdf, "application/pdf")}).json()["id"]

        p1 = client.post(f"/api/reports/{r1_id}/process", headers=h_a)
        p2 = client.post(f"/api/reports/{r2_id}/process", headers=h_a)
        p_nm = client.post(f"/api/reports/{nm_id}/process", headers=h_a)
        assert p1.status_code == 200, p1.text
        assert p2.status_code == 200, p2.text
        assert p_nm.status_code == 200, p_nm.text
        assert len(p_nm.json()["measurements"]) == 0

        # Non-medical explanation returns rejection message, no medical explanation
        exp_nm = client.get(f"/api/reports/{nm_id}/explanation?language=en", headers=h_a)
        assert exp_nm.status_code == 200
        nm_body = exp_nm.json()
        assert nm_body["is_supported_medical_report"] is False
        assert nm_body["document_status"] == "non_medical"
        assert nm_body["rejection_message"] == NON_MEDICAL_REJECTION_MESSAGE
        assert nm_body["full_explanation"] is None

        # Explain Report 1 (before confirmation! Readable digital PDF values must be explained!)
        exp1_res = client.get(f"/api/reports/{r1_id}/explanation?language=en", headers=h_a)
        assert exp1_res.status_code == 200, exp1_res.text
        e1 = exp1_res.json()
        assert e1["is_supported_medical_report"] is True
        assert e1["explanation_record_id"] is not None
        fe1 = e1["full_explanation"]
        assert fe1["report_date"] == "2026-12-21" or "2026" in str(fe1["report_date"])
        assert "No explicit diagnosis was identified" not in fe1["section_1_summary"]
        assert "Awaiting confirmation" not in str(fe1)
        assert "OCR confidence" not in str(fe1)
        assert "UNREADABLE" not in str(fe1)

        by_test_1 = {row["test_name"]: row for row in fe1["section_3_lab_results"]}
        assert set(by_test_1) == {"TSH", "T3", "Total T4", "Free T4"}
        assert by_test_1["TSH"]["status_key"] == "high"
        assert by_test_1["T3"]["status_key"] == "within"
        assert by_test_1["Total T4"]["status_key"] == "at_lower"
        assert by_test_1["Free T4"]["status_key"] == "low"

        # Explain Report 2 & verify separate explanation persisted
        exp2_res = client.get(f"/api/reports/{r2_id}/explanation?language=en", headers=h_a)
        assert exp2_res.status_code == 200
        e2 = exp2_res.json()
        assert e2["report_id"] == r2_id
        assert e2["explanation_record_id"] != e1["explanation_record_id"]
        by_test_2 = {row["test_name"]: row for row in e2["full_explanation"]["section_3_lab_results"]}
        assert by_test_2["TSH"]["status_key"] == "high"
        assert by_test_2["T3"]["status_key"] == "within"
        assert by_test_2["Total T4"]["status_key"] == "within"
        assert by_test_2["Free T4"]["status_key"] == "low"

        # Multilingual KN and HI
        for lang_code in ("kn", "hi"):
            rl = client.get(f"/api/reports/{r1_id}/explanation?language={lang_code}", headers=h_a)
            assert rl.status_code == 200
            assert rl.json()["language"] == lang_code
            assert rl.json()["full_explanation"]["section_1_summary"]

        # Reopening Report 1 retrieves saved explanation; POST regenerates without duplicate rows
        reopen = client.get(f"/api/reports/{r1_id}/explanation?language=en", headers=h_a)
        assert reopen.status_code == 200
        assert reopen.json()["explanation_record_id"] == e1["explanation_record_id"]

        regen = client.post(f"/api/reports/{r1_id}/explanation?language=en", headers=h_a)
        assert regen.status_code == 200
        assert regen.json()["explanation_record_id"] == e1["explanation_record_id"]

        # Cross-patient access denied
        denied = client.get(f"/api/reports/{r1_id}/explanation?language=en", headers=h_b)
        assert denied.status_code == 403

        # Confirm measurements on Report 1 & Report 2 and verify Longitudinal Tracking APIs
        for rep_id, proc_json in ((r1_id, p1.json()), (r2_id, p2.json())):
            confirmations = [
                {
                    "measurement_id": m["id"],
                    "numerical_value": m["numerical_value"],
                    "unit": m["unit"],
                    "patient_confirmed": True,
                }
                for m in proc_json["measurements"]
            ]
            c_res = client.post(
                f"/api/reports/{rep_id}/confirm-extractions",
                headers=h_a,
                json={"confirmations": confirmations},
            )
            assert c_res.status_code == 200, c_res.text

        hist = client.get("/api/patients/me/health-history", headers=h_a)
        summ = client.get("/api/patients/me/health-summary", headers=h_a)
        trends = client.get("/api/patients/me/health-trends", headers=h_a)
        assert hist.status_code == 200
        assert summ.status_code == 200
        assert trends.status_code == 200
        assert trends.json()["total_reports_considered"] == 2
        tsh_trend = next(s for s in trends.json()["trends"] if s["parameter"] == "TSH")
        assert len(tsh_trend["chart_points"]) == 2

        # Verify no duplicate ReportExplanation rows in PostgreSQL
        db_gen = get_db()
        db = next(db_gen)
        try:
            actor_uid, _ = decode_access_token(tok_a)
            set_rls_user_context(db, actor_uid)
            cnt = db.execute(
                select(func.count(ReportExplanation.id)).where(
                    ReportExplanation.report_id == uuid.UUID(r1_id),
                    ReportExplanation.language == "en",
                )
            ).scalar_one()
            assert cnt == 1
        finally:
            try:
                next(db_gen)
            except StopIteration:
                pass
