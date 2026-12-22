import base64
import logging
import secrets
import uuid
from io import BytesIO
from pathlib import Path
from urllib.parse import quote_plus, unquote, urlparse

import cv2
import numpy as np
import psycopg
import pymupdf
import pytest
from alembic import command
from alembic.config import Config
from dotenv import dotenv_values
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw
from psycopg import sql
from sqlalchemy import select

from app.ai import ocr_engine
from app.core.config import get_settings
from app.database.connection import get_db, reset_database_engine, set_rls_user_context
from app.main import app
from app.models.measurement import Measurement
from app.models.report import Report, ReportExtraction


def _make_printed_pdf(pages_lines: list[list[str]]) -> bytes:
    """Create a synthetic printed multi-page medical PDF using PyMuPDF."""
    doc = pymupdf.open()
    for page_lines in pages_lines:
        page = doc.new_page(width=595, height=842)
        y = 50
        for line in page_lines:
            page.insert_text((45, y), line, fontsize=11, fontname="helv")
            y += 20
    buf = doc.tobytes()
    doc.close()
    return buf


def _make_scanned_pdf_from_image(img_bytes: bytes) -> bytes:
    """Create a synthetic image-only PDF with no embedded text layer."""
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    page.insert_image(pymupdf.Rect(40, 40, 540, 600), stream=img_bytes)
    buf = doc.tobytes()
    doc.close()
    return buf


def _make_synthetic_report_image(fmt: str, text_lines: list[str]) -> bytes:
    """Render synthetic text onto a PNG or JPEG image for OpenCV preprocessing + OCR tests."""
    img = Image.new("RGB", (1000, 700), color=(248, 250, 252))
    draw = ImageDraw.Draw(img)
    y = 40
    for line in text_lines:
        draw.text((40, y), line, fill=(15, 23, 42))
        y += 38
    buf = BytesIO()
    img.save(buf, format=fmt)
    return buf.getvalue()


def _load_privileged_pg_parts() -> tuple[str, int, str, str]:
    env_path = Path(__file__).resolve().parents[1] / ".env"
    if not env_path.exists():
        pytest.skip("backend/.env not present; skipping live PostgreSQL Phase 5 tests.")
    cfg = dotenv_values(env_path)
    mig_url = (cfg.get("MIGRATION_DATABASE_URL") or "").strip()
    if not mig_url:
        pytest.skip("MIGRATION_DATABASE_URL not configured in backend/.env.")
    parsed = urlparse(mig_url.replace("postgresql+psycopg://", "postgresql://", 1))
    return (
        parsed.hostname or "localhost",
        parsed.port or 5432,
        unquote(parsed.username or "postgres"),
        unquote(parsed.password or ""),
    )


@pytest.fixture(scope="module")
def pg_phase5_env(tmp_path_factory):
    host, port, admin_user, admin_pw = _load_privileged_pg_parts()
    suffix = uuid.uuid4().hex[:8]
    test_db = f"medguard_p5_test_{suffix}"
    test_role = f"medguard_p5_role_{suffix}"
    test_role_pw = f"P5Test!{suffix}77"
    storage_dir = tmp_path_factory.mktemp("p5_private_storage")

    admin_url = f"postgresql+psycopg://{quote_plus(admin_user)}:{quote_plus(admin_pw)}@{host}:{port}/{test_db}"
    runtime_url = f"postgresql+psycopg://{quote_plus(test_role)}:{quote_plus(test_role_pw)}@{host}:{port}/{test_db}"

    with psycopg.connect(host=host, port=port, user=admin_user, password=admin_pw, dbname="postgres", autocommit=True) as adm:
        with adm.cursor() as cur:
            cur.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(test_db)))
            cur.execute(
                sql.SQL(
                    "CREATE ROLE {} WITH LOGIN PASSWORD {} NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOBYPASSRLS"
                ).format(sql.Identifier(test_role), sql.Literal(test_role_pw))
            )

    try:
        alembic_cfg = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
        alembic_cfg.set_main_option("sqlalchemy.url", admin_url)
        command.upgrade(alembic_cfg, "head")

        with psycopg.connect(host=host, port=port, user=admin_user, password=admin_pw, dbname=test_db, autocommit=True) as db_conn:
            with db_conn.cursor() as cur:
                cur.execute(sql.SQL("GRANT CONNECT ON DATABASE {} TO {}").format(sql.Identifier(test_db), sql.Identifier(test_role)))
                cur.execute(sql.SQL("GRANT USAGE ON SCHEMA public TO {}").format(sql.Identifier(test_role)))
                cur.execute(sql.SQL("GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO {}").format(sql.Identifier(test_role)))

        yield {
            "runtime_url": runtime_url,
            "admin_url": admin_url,
            "storage_dir": storage_dir,
            "aes_key": base64.urlsafe_b64encode(secrets.token_bytes(32)).decode("ascii"),
        }
    finally:
        reset_database_engine()
        with psycopg.connect(host=host, port=port, user=admin_user, password=admin_pw, dbname="postgres", autocommit=True) as adm:
            with adm.cursor() as cur:
                cur.execute(
                    "SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname = %s AND pid <> pg_backend_pid()",
                    (test_db,),
                )
                cur.execute(sql.SQL("DROP DATABASE IF EXISTS {}").format(sql.Identifier(test_db)))
                cur.execute(sql.SQL("DROP ROLE IF EXISTS {}").format(sql.Identifier(test_role)))


@pytest.fixture()
def client_env(pg_phase5_env, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", pg_phase5_env["runtime_url"])
    monkeypatch.setenv("MIGRATION_DATABASE_URL", pg_phase5_env["admin_url"])
    monkeypatch.setenv("SECRET_KEY", "phase5-isolated-test-secret-key-at-least-32-bytes")
    monkeypatch.setenv("REPORT_ENCRYPTION_KEY", pg_phase5_env["aes_key"])
    monkeypatch.setenv("PRIVATE_STORAGE_DIR", str(pg_phase5_env["storage_dir"]))
    get_settings.cache_clear()
    reset_database_engine()
    with TestClient(app) as tc:
        yield tc, pg_phase5_env
    reset_database_engine()
    get_settings.cache_clear()


def _register_patient(client: TestClient, prefix: str) -> dict:
    email = f"{prefix}.{uuid.uuid4().hex[:6]}@synthetic.test"
    res = client.post(
        "/api/auth/register",
        json={
            "email": email,
            "password": "Synthetic#Password2026",
            "full_name": f"Synthetic {prefix}",
            "preferred_language": "en",
        },
    )
    assert res.status_code == 201, res.text
    b = res.json()
    return {
        "email": email,
        "headers": {"Authorization": f"Bearer {b['access_token']}"},
        "user_id": uuid.UUID(b["user"]["id"]),
        "profile_id": uuid.UUID(b["profile"]["id"]),
    }


def test_1_5_6_7_8_12_13_printed_multipage_pdf_extraction_and_confirmation(client_env, caplog):
    """
    Tests 1, 5, 6, 7, 8, 12, 13 on an actual multi-page printed PDF:
    - Multi-page PDF extraction via PyMuPDF
    - Parameter, unit, reference range, date, and page-number extraction
    - Temp file cleanup in _tmp_ocr
    - Encrypted text persistence in PostgreSQL + PRIVATE_STORAGE_DIR
    - No medical content leaked in logs
    - Patient confirmation & correction workflow
    """
    client, env = client_env
    patient = _register_patient(client, "pdf_multi")

    pdf_bytes = _make_printed_pdf(
        [
            [
                "SYNTHETIC TEST DIAGNOSTICS LAB (NOT REAL DATA)",
                "Patient Name: Synthetic PDF Multi",
                "Report Date: 2026-04-10",
                "Hemoglobin 13.6 g/dL 12.0 - 16.5 Normal",
                "WBC Count 7400 cells/uL 4000 - 11000 Normal",
                "RBC Count 4.8 million/uL 4.2 - 5.9 Normal",
                "Platelets 250 x10^3/uL 150 - 450 Normal",
            ],
            [
                "Page 2 - Metabolic & Endocrine Panel (SYNTHETIC)",
                "Fasting Glucose 108 mg/dL 70 - 99 High",
                "Serum Creatinine 0.92 mg/dL 0.6 - 1.3 Normal",
                "Total Cholesterol 198 mg/dL 125 - 200 Normal",
                "Vitamin D 24 ng/mL 30 - 100 Low",
                "TSH 2.9 mIU/L 0.4 - 4.5 Normal",
                "HbA1c 5.8",  # Missing unit & range -> must flag needs_manual_confirmation=True
            ],
        ]
    )

    up = client.post(
        "/api/reports/upload",
        headers=patient["headers"],
        files={"file": ("synthetic_multipage.pdf", pdf_bytes, "application/pdf")},
    )
    assert up.status_code == 201, up.text
    report_id = up.json()["id"]

    with caplog.at_level(logging.INFO, logger="medguard.ocr"):
        proc = client.post(f"/api/reports/{report_id}/process", headers=patient["headers"])
    assert proc.status_code == 200, proc.text
    body = proc.json()
    assert body["processing_status"] == "extracted"
    assert body["extraction"]["page_count"] == 2
    assert body["extraction"]["ocr_engine"] == "pymupdf_embedded_text"
    assert len(body["extraction"]["pages"]) == 2

    # 12. Verify temporary decrypted files are completely deleted after processing
    tmp_ocr_dir = Path(env["storage_dir"]) / "_tmp_ocr"
    assert not list(tmp_ocr_dir.rglob("*")), "Temporary decrypted OCR files were not cleaned up!"

    # Verify sensitive medical content is NEVER logged
    log_text = "\n".join(r.getMessage() for r in caplog.records)
    assert "Hemoglobin" not in log_text
    assert "13.6" not in log_text
    assert "Fasting Glucose" not in log_text

    # 6, 7, 8. Verify extracted parameters, units, printed ranges, page numbers, and confirmation flags
    by_name = {m["test_name"]: m for m in body["measurements"]}
    assert by_name["Hemoglobin"]["numerical_value"] == 13.6
    assert by_name["Hemoglobin"]["unit"].lower() == "g/dl"
    assert by_name["Hemoglobin"]["reference_min"] == 12.0
    assert by_name["Hemoglobin"]["reference_max"] == 16.5
    assert by_name["Hemoglobin"]["page_number"] == 1
    assert by_name["Hemoglobin"]["measured_at"].startswith("2026-04-10")
    assert by_name["Hemoglobin"]["needs_manual_confirmation"] is False

    assert by_name["Fasting Blood Glucose"]["page_number"] == 2
    assert by_name["TSH"]["unit"].lower() == "miu/l"
    assert by_name["Vitamin D"]["reference_min"] == 30.0
    assert by_name["HbA1c"]["needs_manual_confirmation"] is True
    assert by_name["HbA1c"]["unit"] is None

    # 13. Verify encrypted extraction payload on disk & DB persistence
    ext_get = client.get(f"/api/reports/{report_id}/extraction", headers=patient["headers"])
    assert ext_get.status_code == 200
    assert len(ext_get.json()["pages"]) == 2

    db = next(get_db())
    try:
        set_rls_user_context(db, patient["user_id"])
        ext_row = db.execute(
            select(ReportExtraction).where(ReportExtraction.report_id == uuid.UUID(report_id))
        ).scalar_one()
        ext_blob = (Path(env["storage_dir"]) / ext_row.extracted_text_storage_key).read_bytes()
        assert b"Hemoglobin" not in ext_blob
    finally:
        db.close()

    # Patient confirms/corrects uncertain HbA1c extraction
    hba1c_id = by_name["HbA1c"]["id"]
    confirm_res = client.post(
        f"/api/reports/{report_id}/confirm-extractions",
        headers=patient["headers"],
        json={
            "confirmations": [
                {
                    "measurement_id": hba1c_id,
                    "unit": "%",
                    "reference_min": 4.0,
                    "reference_max": 5.6,
                    "reference_range_text": "4.0 - 5.6",
                    "patient_confirmed": True,
                    "confirmation_notes": "Verified against printed lab sheet",
                }
            ]
        },
    )
    assert confirm_res.status_code == 200, confirm_res.text
    assert confirm_res.json()["updated_count"] == 1
    updated_hba1c = next(m for m in confirm_res.json()["measurements"] if m["id"] == hba1c_id)
    assert updated_hba1c["patient_confirmed"] is True
    assert updated_hba1c["needs_manual_confirmation"] is False
    assert updated_hba1c["unit"] == "%"


def test_2_3_4_9_scanned_pdf_jpg_png_and_low_confidence_ocr(client_env, monkeypatch):
    """
    Tests 2, 3, 4, 9: Scanned PDF, JPG, PNG extraction through real OpenCV preprocessing
    (and real Tesseract if installed on host, or deterministic hook when tesseract.exe is absent),
    plus low-confidence OCR handling.
    """
    client, env = client_env
    patient = _register_patient(client, "ocr_img")

    sample_lines = [
        "SYNTHETIC SCANNED REPORT",
        "Report Date: 2026-05-01",
        "Hemoglobin 12.4 g/dL 12.0 - 16.5",
        "Glucose 96 mg/dL 70 - 99",
    ]
    png_bytes = _make_synthetic_report_image("PNG", sample_lines)
    jpg_bytes = _make_synthetic_report_image("JPEG", sample_lines)
    scanned_pdf_bytes = _make_scanned_pdf_from_image(png_bytes)

    real_tesseract = ocr_engine.resolve_tesseract_binary()
    if not real_tesseract:
        monkeypatch.setattr(ocr_engine, "resolve_tesseract_binary", lambda: "mock-tesseract")
        monkeypatch.setattr(
            ocr_engine,
            "_run_tesseract_on_gray",
            lambda img, cmd: ("\n".join(sample_lines), 88.5),
        )

    for fname, data, mime in [
        ("synthetic_scan.png", png_bytes, "image/png"),
        ("synthetic_scan.jpg", jpg_bytes, "image/jpeg"),
        ("synthetic_scanned.pdf", scanned_pdf_bytes, "application/pdf"),
    ]:
        up = client.post(
            "/api/reports/upload",
            headers=patient["headers"],
            files={"file": (fname, data, mime)},
        )
        assert up.status_code == 201, up.text
        rid = up.json()["id"]

        proc = client.post(f"/api/reports/{rid}/process", headers=patient["headers"])
        assert proc.status_code == 200, proc.text
        res = proc.json()
        assert "tesseract" in res["extraction"]["ocr_engine"]
        assert res["extraction"]["average_confidence"] is not None
        names = {m["test_name"] for m in res["measurements"]}
        assert "Hemoglobin" in names

    # 9. Low-confidence OCR handling marks measurements for manual confirmation
    monkeypatch.setattr(ocr_engine, "resolve_tesseract_binary", lambda: "mock-tesseract")
    monkeypatch.setattr(
        ocr_engine,
        "_run_tesseract_on_gray",
        lambda img, cmd: ("Hemoglobin 11.9 g/dL 12.0 - 16.5", 45.0),
    )
    up_low = client.post(
        "/api/reports/upload",
        headers=patient["headers"],
        files={"file": ("low_conf.png", png_bytes, "image/png")},
    )
    rid_low = up_low.json()["id"]
    proc_low = client.post(f"/api/reports/{rid_low}/process", headers=patient["headers"])
    assert proc_low.status_code == 200
    assert proc_low.json()["measurements"][0]["needs_manual_confirmation"] is True
    assert proc_low.json()["measurements"][0]["patient_confirmed"] is False

    # Empty OCR output fails gracefully with 422 and records failed extraction
    monkeypatch.setattr(ocr_engine, "_run_tesseract_on_gray", lambda img, cmd: ("   ", 0.0))
    up_empty = client.post(
        "/api/reports/upload",
        headers=patient["headers"],
        files={"file": ("blank.png", png_bytes, "image/png")},
    )
    rid_empty = up_empty.json()["id"]
    proc_empty = client.post(f"/api/reports/{rid_empty}/process", headers=patient["headers"])
    assert proc_empty.status_code == 422
    ext_failed = client.get(f"/api/reports/{rid_empty}/extraction", headers=patient["headers"])
    assert ext_failed.status_code == 200
    assert ext_failed.json()["extraction_status"] == "failed"


def test_10_11_corrupted_document_and_patient_access_control(client_env):
    """Tests 10 & 11: Corrupted PDF handling during processing and strict cross-patient / consent access."""
    client, env = client_env
    patient_a = _register_patient(client, "ocr_owner")
    patient_b = _register_patient(client, "ocr_other")
    family_c = _register_patient(client, "ocr_family")

    pdf_bytes = _make_printed_pdf(
        [["SYNTHETIC REPORT", "Report Date: 2026-04-12", "Hemoglobin 14.0 g/dL 12.0 - 16.5"]]
    )
    up = client.post(
        "/api/reports/upload",
        headers=patient_a["headers"],
        files={"file": ("synthetic_a.pdf", pdf_bytes, "application/pdf")},
    )
    rid = up.json()["id"]
    assert client.post(f"/api/reports/{rid}/process", headers=patient_a["headers"]).status_code == 200

    # Patient B cannot process, read extraction, read measurements, or confirm Patient A's report
    assert client.post(f"/api/reports/{rid}/process", headers=patient_b["headers"]).status_code == 403
    assert client.get(f"/api/reports/{rid}/extraction", headers=patient_b["headers"]).status_code == 403
    assert client.get(f"/api/reports/{rid}/measurements", headers=patient_b["headers"]).status_code == 403
    assert (
        client.post(
            f"/api/reports/{rid}/confirm-extractions",
            headers=patient_b["headers"],
            json={"confirmations": [{"measurement_id": str(uuid.uuid4()), "patient_confirmed": True}]},
        ).status_code
        == 403
    )

    # Family C with read_measurements consent can read measurements, NOT process or confirm edits
    grant = client.post(
        "/api/consents/",
        headers=patient_a["headers"],
        json={
            "authorized_user_email": family_c["email"],
            "access_scope": "read_measurements",
            "target_report_id": rid,
        },
    )
    assert grant.status_code == 201
    assert client.get(f"/api/reports/{rid}/measurements", headers=family_c["headers"]).status_code == 200
    assert client.get(f"/api/reports/{rid}/extraction", headers=family_c["headers"]).status_code == 403
    assert client.post(f"/api/reports/{rid}/process", headers=family_c["headers"]).status_code == 403

    # 10. Simulate corrupted stored payload that fails PDF parsing during OCR processing
    up_bad = client.post(
        "/api/reports/upload",
        headers=patient_a["headers"],
        files={"file": ("will_corrupt.pdf", pdf_bytes, "application/pdf")},
    )
    rid_bad = up_bad.json()["id"]

    # Replace stored encrypted blob cleanly with encrypted garbage bytes so decryption passes but PDF parser rejects it
    from app.services.encryption_service import encrypt_and_store_report
    import hashlib

    bad_payload = b"%PDF-1.4\ncorrupted-stream-data"
    bad_sum = hashlib.sha256(bad_payload).hexdigest()
    enc_meta = encrypt_and_store_report(
        bad_payload,
        report_id=uuid.UUID(rid_bad),
        patient_id=patient_a["profile_id"],
        file_checksum=bad_sum,
    )
    db = next(get_db())
    try:
        set_rls_user_context(db, patient_a["user_id"])
        rep_row = db.execute(select(Report).where(Report.id == uuid.UUID(rid_bad))).scalar_one()
        rep_row.storage_key = enc_meta.storage_key
        rep_row.encryption_nonce = enc_meta.encryption_nonce
        rep_row.encryption_tag = enc_meta.encryption_tag
        rep_row.file_checksum = bad_sum
        db.commit()
    finally:
        db.close()

    proc_bad = client.post(f"/api/reports/{rid_bad}/process", headers=patient_a["headers"])
    assert proc_bad.status_code == 422
    tmp_ocr_dir = Path(env["storage_dir"]) / "_tmp_ocr"
    assert not list(tmp_ocr_dir.rglob("*"))
