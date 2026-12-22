import json
from pathlib import Path

import cv2
import numpy as np
import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.core.database import Base, get_engine, init_db
from app.demo.synthetic_generator import ensure_synthetic_assets_and_trusted_records
from app.main import app
from app.ocr.extractor import is_tesseract_available
from app.ocr.preprocessor import preprocess_for_ocr


@pytest.fixture(scope="module")
def client(tmp_path_factory):
    tmp_dir = tmp_path_factory.mktemp("medguard_test")
    settings = get_settings()
    settings.DATABASE_URL = f"sqlite:///{(tmp_dir / 'test.db').as_posix()}"
    settings.UPLOAD_DIR = str(tmp_dir / "encrypted_storage")
    settings.SYNTHETIC_DIR = str(tmp_dir / "synthetic_reports")

    # Reset cached engine for clean test DB
    import app.core.database as db_mod

    db_mod._engine = None
    db_mod._SessionLocal = None
    init_db()

    with TestClient(app) as tc:
        yield tc


def _register_and_login(client: TestClient, email: str, full_name: str, role: str = "patient", lang: str = "en"):
    reg = client.post(
        "/api/auth/register",
        json={
            "email": email,
            "full_name": full_name,
            "password": "StrongPassword123!",
            "role": role,
            "preferred_language": lang,
        },
    )
    assert reg.status_code == 201, reg.text
    login = client.post("/api/auth/login", json={"email": email, "password": "StrongPassword123!"})
    assert login.status_code == 200, login.text
    data = login.json()
    return data["access_token"], data["user"]


def test_opencv_preprocessing_pipeline():
    # Create a synthetic noisy/tilted grayscale-like document image
    img = np.full((600, 900, 3), 245, dtype=np.uint8)
    cv2.putText(img, "Hemoglobin 13.4 g/dL", (60, 150), cv2.FONT_HERSHEY_SIMPLEX, 1.1, (20, 20, 20), 2)
    processed, metrics = preprocess_for_ocr(img)
    assert processed.ndim == 2
    assert metrics.width >= 1400
    assert metrics.blur_score > 0


def test_full_end_to_end_acceptance_workflow(client: TestClient):
    # 1. Patient A registers and logs in
    token_a, user_a = _register_and_login(client, "aarav@example.com", "Aarav Sharma", role="patient", lang="en")
    headers_a = {"Authorization": f"Bearer {token_a}"}

    # 2. Check synthetic samples are available
    samples_res = client.get("/api/demo/synthetic-samples", headers=headers_a)
    assert samples_res.status_code == 200
    samples = samples_res.json()["samples"]
    assert len(samples) >= 3

    # 3. Upload Baseline Jan 2026 Synthetic Report (matches TrustedLabRecord SYNTH-LAB-2026-001)
    jan_bytes = client.get("/api/demo/synthetic-samples/synthetic_report_jan_2026.pdf", headers=headers_a).content
    up_jan = client.post(
        "/api/reports/upload",
        headers=headers_a,
        files={"file": ("synthetic_report_jan_2026.pdf", jan_bytes, "application/pdf")},
        data={"is_synthetic": "true"},
    )
    assert up_jan.status_code == 201, up_jan.text
    rep_jan = up_jan.json()
    assert rep_jan["verification_status"] == "Verified Against Trusted Source"
    assert len(rep_jan["parameters"]) >= 8

    # Verify AES-256-GCM encryption on disk: raw plaintext must NOT appear in encrypted blob
    enc_files = list((Path(get_settings().UPLOAD_DIR) / f"patient_{user_a['id']}").glob("*.enc"))
    assert len(enc_files) == 1
    raw_cipher = enc_files[0].read_bytes()
    assert b"Hemoglobin" not in raw_cipher
    assert b"%PDF" not in raw_cipher

    # 4. Duplicate detection on re-upload of identical file
    up_dup = client.post(
        "/api/reports/upload",
        headers=headers_a,
        files={"file": ("synthetic_report_jan_2026.pdf", jan_bytes, "application/pdf")},
        data={"is_synthetic": "true"},
    )
    assert up_dup.status_code == 201
    assert up_dup.json()["verification_status"] == "Duplicate Detected"

    # 5. Upload Follow-up Mar 2026 Synthetic Report (contains abnormal values, still matches trusted record)
    mar_bytes = client.get("/api/demo/synthetic-samples/synthetic_report_mar_2026.pdf", headers=headers_a).content
    up_mar = client.post(
        "/api/reports/upload",
        headers=headers_a,
        files={"file": ("synthetic_report_mar_2026.pdf", mar_bytes, "application/pdf")},
        data={"is_synthetic": "true"},
    )
    assert up_mar.status_code == 201
    rep_mar = up_mar.json()
    # Abnormal values alone do NOT make it fake!
    assert rep_mar["verification_status"] == "Verified Against Trusted Source"

    # 6. Upload Intentional Inconsistency Sample
    inc_bytes = client.get("/api/demo/synthetic-samples/synthetic_inconsistent_sample.pdf", headers=headers_a).content
    up_inc = client.post(
        "/api/reports/upload",
        headers=headers_a,
        files={"file": ("synthetic_inconsistent_sample.pdf", inc_bytes, "application/pdf")},
        data={"is_synthetic": "true"},
    )
    assert up_inc.status_code == 201
    assert up_inc.json()["verification_status"] == "Possible Inconsistency"

    # 7. Multilingual explanations in English, Kannada, and Hindi
    for lang, expected_word in [("en", "Hemoglobin"), ("kn", "ಹಿಮೋಗ್ಲೋಬಿನ್"), ("hi", "हीमोग्लोबिन")]:
        exp = client.get(f"/api/reports/{rep_mar['id']}/explain?lang={lang}", headers=headers_a)
        assert exp.status_code == 200
        body = exp.json()
        assert body["language"] == lang
        assert any(expected_word in p["display_name"] for p in body["parameters"])

    # 8. Longitudinal Tracking Trends (Jan -> Mar comparison)
    trends_res = client.get("/api/tracking/trends?parameter_code=HEMOGLOBIN", headers=headers_a)
    assert trends_res.status_code == 200
    series = trends_res.json()["series"]
    assert len(series) == 1
    hb = series[0]
    assert len(hb["points"]) >= 2
    assert hb["delta"] is not None

    # 9. Privacy & Access Control: Another patient CANNOT access Patient A's reports
    token_b, _ = _register_and_login(client, "other_patient@example.com", "Other Patient", role="patient")
    headers_b = {"Authorization": f"Bearer {token_b}"}

    forbidden_detail = client.get(f"/api/reports/{rep_jan['id']}", headers=headers_b)
    assert forbidden_detail.status_code == 403
    forbidden_file = client.get(f"/api/reports/{rep_jan['id']}/file", headers=headers_b)
    assert forbidden_file.status_code == 403
    forbidden_trends = client.get(f"/api/tracking/trends?patient_id={user_a['id']}", headers=headers_b)
    assert forbidden_trends.status_code == 403

    # 10. Consent-based Doctor access: Denied before consent, allowed after grant, denied after revoke
    token_doc, _ = _register_and_login(client, "dr.meera@example.com", "Dr. Meera Rao", role="doctor")
    headers_doc = {"Authorization": f"Bearer {token_doc}"}

    assert client.get(f"/api/reports/{rep_jan['id']}", headers=headers_doc).status_code == 403

    grant = client.post(
        "/api/privacy/consents",
        headers=headers_a,
        json={
            "grantee_email": "dr.meera@example.com",
            "scope": "full",
            "purpose": "Follow-up consultation",
            "expires_in_days": 7,
        },
    )
    assert grant.status_code == 201
    consent_id = grant.json()["id"]

    assert client.get(f"/api/reports/{rep_jan['id']}", headers=headers_doc).status_code == 200
    assert client.get(f"/api/tracking/trends?patient_id={user_a['id']}", headers=headers_doc).status_code == 200

    rev = client.delete(f"/api/privacy/consents/{consent_id}", headers=headers_a)
    assert rev.status_code == 200
    assert client.get(f"/api/reports/{rep_jan['id']}", headers=headers_doc).status_code == 403

    # 11. Health Assistant (no automatic dosages) & Reminders
    ask = client.post(
        "/api/assistant/ask",
        headers=headers_a,
        json={"query": "What should I do for mild fever?", "language": "kn"},
    )
    assert ask.status_code == 200
    assert ask.json()["matched_topic"] == "fever"
    assert "ಜ್ವರ" in ask.json()["title"]

    rem = client.post(
        "/api/reminders",
        headers=headers_a,
        json={
            "title": "Repeat HbA1c test",
            "reminder_type": "follow_up",
            "schedule_date": "2026-06-01",
            "schedule_time": "08:30",
        },
    )
    assert rem.status_code == 201
    assert len(client.get("/api/reminders", headers=headers_a).json()["reminders"]) == 1

    # 12. Audit logs recorded for patient
    logs = client.get("/api/privacy/audit-logs", headers=headers_a).json()["audit_logs"]
    actions = {l["action"] for l in logs}
    assert "report_uploaded_and_encrypted" in actions
    assert "consent_granted" in actions
    assert "consent_revoked" in actions

    # 13. Patient can decrypt and download original PDF bytes, then delete report
    dl = client.get(f"/api/reports/{rep_jan['id']}/file", headers=headers_a)
    assert dl.status_code == 200
    assert dl.content == jan_bytes

    del_res = client.delete(f"/api/reports/{rep_jan['id']}", headers=headers_a)
    assert del_res.status_code == 200
    assert client.get(f"/api/reports/{rep_jan['id']}", headers=headers_a).status_code == 404


def test_responsible_statuses_and_png_ocr_hook(client: TestClient, monkeypatch):
    token, _ = _register_and_login(client, "priya@example.com", "Priya Nair", role="patient")
    headers = {"Authorization": f"Bearer {token}"}

    # 1. PNG OCR flow (exercises OpenCV preprocessing; monkeypatches tesseract binary invocation)
    import app.ocr.extractor as ext_mod

    monkeypatch.setattr(ext_mod, "resolve_tesseract_binary", lambda: "mock-tesseract")
    monkeypatch.setattr(
        ext_mod,
        "_run_tesseract_on_processed",
        lambda img, cmd: (
            "City Care Diagnostic Laboratory\n"
            "Patient Name: Priya Nair\n"
            "Report Date: 2026-05-02\n"
            "Hemoglobin 13.2 g/dL 12.0 - 16.5 Normal\n"
            "Fasting Blood Glucose 92 mg/dL 70 - 99 Normal",
            94.5,
        ),
    )

    png_bytes = client.get("/api/demo/synthetic-samples/synthetic_report_scan_apr_2026.png", headers=headers).content
    res_clean = client.post(
        "/api/reports/upload",
        headers=headers,
        files={"file": ("scan.png", png_bytes, "image/png")},
        data={"is_synthetic": "true"},
    )
    assert res_clean.status_code == 201, res_clean.text
    assert res_clean.json()["ocr_engine"] == "opencv+tesseract"
    assert res_clean.json()["verification_status"] == "No Issue Detected in Available Checks"

    # 2. Incomplete distinct blurry image -> Needs Manual Review
    blurry_arr = np.full((300, 500, 3), 230, dtype=np.uint8)
    _, enc_png = cv2.imencode(".png", blurry_arr)
    blurry_bytes = enc_png.tobytes()
    monkeypatch.setattr(ext_mod, "_run_tesseract_on_processed", lambda img, cmd: ("Unreadable partial scan", 42.0))
    res_manual = client.post(
        "/api/reports/upload",
        headers=headers,
        files={"file": ("blurry.png", blurry_bytes, "image/png")},
        data={"is_synthetic": "true"},
    )
    assert res_manual.status_code == 201, res_manual.text
    assert res_manual.json()["verification_status"] == "Needs Manual Review"

