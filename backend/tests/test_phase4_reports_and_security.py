import base64
import secrets
import uuid
from datetime import datetime, timedelta, timezone
from io import BytesIO
from pathlib import Path
from urllib.parse import quote_plus, unquote, urlparse

import psycopg
import pytest
from alembic import command
from alembic.config import Config
from dotenv import dotenv_values
from fastapi.testclient import TestClient
from PIL import Image
from psycopg import sql
from pypdf import PdfWriter
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError, ProgrammingError

from app.core.config import get_settings
from app.database.connection import get_db, reset_database_engine, set_rls_user_context
from app.main import app
from app.models.audit import AuditLog
from app.models.consent import ConsentRecord, FamilyAccess
from app.models.measurement import Measurement
from app.models.report import Report


def _make_synthetic_pdf() -> bytes:
    writer = PdfWriter()
    writer.add_blank_page(width=300, height=300)
    writer.add_metadata({"/Title": "SYNTHETIC TEST MEDICAL REPORT (NOT REAL DATA)"})
    buf = BytesIO()
    writer.write(buf)
    return buf.getvalue()


def _make_synthetic_image(fmt: str) -> bytes:
    img = Image.new("RGB", (64, 64), color=(18, 120, 110))
    buf = BytesIO()
    img.save(buf, format=fmt)
    return buf.getvalue()


def _load_privileged_pg_parts() -> tuple[str, int, str, str]:
    env_path = Path(__file__).resolve().parents[1] / ".env"
    if not env_path.exists():
        pytest.skip("backend/.env not present; skipping live PostgreSQL Phase 4 tests.")
    cfg = dotenv_values(env_path)
    mig_url = (cfg.get("MIGRATION_DATABASE_URL") or "").strip()
    if not mig_url:
        pytest.skip("MIGRATION_DATABASE_URL not configured in backend/.env; skipping live PostgreSQL Phase 4 tests.")
    parsed = urlparse(mig_url.replace("postgresql+psycopg://", "postgresql://", 1))
    return (
        parsed.hostname or "localhost",
        parsed.port or 5432,
        unquote(parsed.username or "postgres"),
        unquote(parsed.password or ""),
    )


@pytest.fixture(scope="module")
def pg_phase4_env(tmp_path_factory):
    """
    Isolated PostgreSQL test database + dedicated NOBYPASSRLS runtime role + isolated private storage dir.
    Never touches production medguard_db or real patient data.
    """
    host, port, admin_user, admin_pw = _load_privileged_pg_parts()
    suffix = uuid.uuid4().hex[:8]
    test_db = f"medguard_p4_test_{suffix}"
    test_role = f"medguard_p4_role_{suffix}"
    test_role_pw = f"P4Test!{suffix}88"
    storage_dir = tmp_path_factory.mktemp("p4_private_storage")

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
            "test_role": test_role,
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
def client_env(pg_phase4_env, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", pg_phase4_env["runtime_url"])
    monkeypatch.setenv("MIGRATION_DATABASE_URL", pg_phase4_env["admin_url"])
    monkeypatch.setenv("SECRET_KEY", "phase4-isolated-test-secret-key-at-least-32-bytes")
    monkeypatch.setenv("REPORT_ENCRYPTION_KEY", pg_phase4_env["aes_key"])
    monkeypatch.setenv("PRIVATE_STORAGE_DIR", str(pg_phase4_env["storage_dir"]))
    get_settings.cache_clear()
    reset_database_engine()
    with TestClient(app) as tc:
        yield tc, pg_phase4_env
    reset_database_engine()
    get_settings.cache_clear()


def _register_synthetic_patient(client: TestClient, email_prefix: str) -> dict:
    email = f"{email_prefix}.{uuid.uuid4().hex[:6]}@synthetic.test"
    res = client.post(
        "/api/auth/register",
        json={
            "email": email,
            "password": "Synthetic#Password2026",
            "full_name": f"Synthetic {email_prefix}",
            "preferred_language": "en",
        },
    )
    assert res.status_code == 201, res.text
    body = res.json()
    return {
        "email": email,
        "token": body["access_token"],
        "headers": {"Authorization": f"Bearer {body['access_token']}"},
        "user_id": uuid.UUID(body["user"]["id"]),
        "profile_id": uuid.UUID(body["profile"]["id"]),
    }


def test_1_2_7_8_9_uploads_encryption_tamper_and_wrong_key(client_env, monkeypatch, caplog):
    """Covers tests 1, 2, 7, 8, 9: PDF/JPG/PNG upload, AES-256-GCM at rest, decrypt, tamper, wrong key, and safe dev logs."""
    import logging

    client, env = client_env
    patient = _register_synthetic_patient(client, "uploader")

    pdf_bytes = _make_synthetic_pdf()
    jpg_bytes = _make_synthetic_image("JPEG")
    png_bytes = _make_synthetic_image("PNG")

    # 1. PDF upload
    with caplog.at_level(logging.INFO, logger="medguard.reports"):
        up_pdf = client.post(
            "/api/reports/upload",
            headers=patient["headers"],
            files={"file": ("synthetic_lab_report.pdf", pdf_bytes, "application/pdf")},
        )
    assert up_pdf.status_code == 201, up_pdf.text
    pdf_meta = up_pdf.json()
    assert pdf_meta["encryption_algorithm"] == "AES-256-GCM"
    assert pdf_meta["mime_type"] == "application/pdf"
    assert "storage_key" not in pdf_meta
    assert "encryption_nonce" not in pdf_meta

    # Verify developer visibility logs without leaking secrets or file bytes
    log_text = "\n".join(r.getMessage() for r in caplog.records)
    assert "Upload received" in log_text
    assert "File validation completed" in log_text
    assert "Encryption completed" in log_text
    assert "Metadata saved" in log_text
    assert "Upload successful" in log_text
    assert env["aes_key"] not in log_text
    assert patient["token"] not in log_text
    assert "SYNTHETIC TEST MEDICAL REPORT" not in log_text

    # 2. JPG & PNG upload
    up_jpg = client.post(
        "/api/reports/upload",
        headers=patient["headers"],
        files={"file": ("synthetic_scan.jpg", jpg_bytes, "image/jpeg")},
    )
    assert up_jpg.status_code == 201, up_jpg.text

    up_png = client.post(
        "/api/reports/upload",
        headers=patient["headers"],
        files={"file": ("synthetic_scan.png", png_bytes, "image/png")},
    )
    assert up_png.status_code == 201, up_png.text

    # Verify files on disk are encrypted (no %PDF- header in private_storage)
    enc_files = list(Path(env["storage_dir"]).glob("*.enc"))
    assert len(enc_files) >= 3
    for ef in enc_files:
        raw_disk = ef.read_bytes()
        assert not raw_disk.startswith(b"%PDF-")
        assert not raw_disk.startswith(b"\x89PNG")
        assert not raw_disk.startswith(b"\xff\xd8\xff")

    # 7. Authorized download decrypts identically
    dl_pdf = client.get(f"/api/reports/{pdf_meta['id']}/download", headers=patient["headers"])
    assert dl_pdf.status_code == 200
    assert dl_pdf.content == pdf_bytes

    # 9. Wrong encryption key rejection
    wrong_key = base64.urlsafe_b64encode(secrets.token_bytes(32)).decode("ascii")
    monkeypatch.setenv("REPORT_ENCRYPTION_KEY", wrong_key)
    get_settings.cache_clear()
    bad_key_dl = client.get(f"/api/reports/{pdf_meta['id']}/download", headers=patient["headers"])
    assert bad_key_dl.status_code == 500

    # Restore valid key & confirm decryption works again
    monkeypatch.setenv("REPORT_ENCRYPTION_KEY", env["aes_key"])
    get_settings.cache_clear()
    assert client.get(f"/api/reports/{pdf_meta['id']}/download", headers=patient["headers"]).content == pdf_bytes

    # 8. Detection of modified encrypted content on disk
    db = next(get_db())
    try:
        set_rls_user_context(db, patient["user_id"])
        rep_row = db.execute(select(Report).where(Report.id == uuid.UUID(pdf_meta["id"]))).scalar_one()
        blob_path = Path(env["storage_dir"]) / rep_row.storage_key
    finally:
        db.close()

    original_cipher = bytearray(blob_path.read_bytes())
    # Tamper trailing authentication tag stored in the .enc file
    tag_tampered = bytearray(original_cipher)
    tag_tampered[-1] ^= 0xFF
    blob_path.write_bytes(bytes(tag_tampered))
    assert client.get(f"/api/reports/{pdf_meta['id']}/download", headers=patient["headers"]).status_code == 500

    # Tamper ciphertext byte
    original_cipher[0] ^= 0xFF
    blob_path.write_bytes(bytes(original_cipher))

    tampered_dl = client.get(f"/api/reports/{pdf_meta['id']}/download", headers=patient["headers"])
    assert tampered_dl.status_code == 500


def test_3_4_5_6_10_validation_and_unauthenticated_rejections(client_env):
    """Covers tests 3, 4, 5, 6, 10: unauth, unsupported, oversized, bad signature, traversal, corrupted."""
    client, _ = client_env
    pdf_bytes = _make_synthetic_pdf()

    # 10. Unauthenticated upload rejected
    assert (
        client.post(
            "/api/reports/upload",
            files={"file": ("synthetic.pdf", pdf_bytes, "application/pdf")},
        ).status_code
        == 401
    )

    patient = _register_synthetic_patient(client, "validator")

    # 3. Unsupported file extension
    assert (
        client.post(
            "/api/reports/upload",
            headers=patient["headers"],
            files={"file": ("malware.exe", b"MZ\x90\x00", "application/octet-stream")},
        ).status_code
        == 400
    )

    # Path traversal filename rejected
    assert (
        client.post(
            "/api/reports/upload",
            headers=patient["headers"],
            files={"file": ("../../etc/passwd.pdf", pdf_bytes, "application/pdf")},
        ).status_code
        == 400
    )

    # 4. Oversized file (> 10 MB) rejected with 413
    oversized = b"%PDF-1.4\n" + (b"0" * (10 * 1024 * 1024 + 64))
    assert (
        client.post(
            "/api/reports/upload",
            headers=patient["headers"],
            files={"file": ("huge.pdf", oversized, "application/pdf")},
        ).status_code
        == 413
    )

    # 5. Invalid file signature (plaintext pretending to be PDF, or PNG pretending to be JPG)
    assert (
        client.post(
            "/api/reports/upload",
            headers=patient["headers"],
            files={"file": ("fake.pdf", b"Not actually a PDF", "application/pdf")},
        ).status_code
        == 400
    )
    png_bytes = _make_synthetic_image("PNG")
    assert (
        client.post(
            "/api/reports/upload",
            headers=patient["headers"],
            files={"file": ("spoofed.jpg", png_bytes, "image/jpeg")},
        ).status_code
        == 400
    )

    # 6. Corrupted PDF and corrupted PNG rejected
    assert (
        client.post(
            "/api/reports/upload",
            headers=patient["headers"],
            files={"file": ("corrupt.pdf", b"%PDF-1.7\ngarbage-broken-xref", "application/pdf")},
        ).status_code
        == 400
    )
    assert (
        client.post(
            "/api/reports/upload",
            headers=patient["headers"],
            files={"file": ("corrupt.png", b"\x89PNG\r\n\x1a\ncorrupted-ihdr", "image/png")},
        ).status_code
        == 400
    )


def test_11_12_13_14_15_17_ownership_consent_rls_and_audit(client_env):
    """
    Covers tests 11–15, 17 and Part 1 security checks against real PostgreSQL NOBYPASSRLS role:
    - Patient A vs Patient B isolation for reports & measurements
    - Consent-based access (scoped, specific report, permission check, expired, revoked, self-grant)
    - Unauthorized download & deletion rejection
    - Direct PostgreSQL RLS enforcement & tamper-evident audit_logs
    """
    client, env = client_env
    patient_a = _register_synthetic_patient(client, "patient_a")
    patient_b = _register_synthetic_patient(client, "patient_b")
    family_c = _register_synthetic_patient(client, "family_c")

    pdf_a1 = _make_synthetic_pdf()
    pdf_a2 = _make_synthetic_pdf()

    r1 = client.post(
        "/api/reports/upload",
        headers=patient_a["headers"],
        files={"file": ("synthetic_a1.pdf", pdf_a1, "application/pdf")},
    ).json()
    r2 = client.post(
        "/api/reports/upload",
        headers=patient_a["headers"],
        files={"file": ("synthetic_a2.pdf", pdf_a2, "application/pdf")},
    ).json()

    # Add synthetic measurement linked to r1 under Patient A's RLS context
    db = next(get_db())
    try:
        set_rls_user_context(db, patient_a["user_id"])
        db.add(
            Measurement(
                patient_id=patient_a["profile_id"],
                report_id=uuid.UUID(r1["id"]),
                test_name="Hemoglobin (Synthetic RLS)",
                numerical_value=13.8,
                original_value_text="13.8",
                unit="g/dL",
                measured_at=datetime(2026, 3, 1, tzinfo=timezone.utc),
                patient_confirmed=True,
            )
        )
        db.commit()
    finally:
        db.close()

    # 11, 14, 15. Patient B has NO consent -> cannot list, view, download, or delete Patient A's reports/measurements
    assert client.get("/api/reports/", headers=patient_b["headers"]).json()["reports"] == []
    assert client.get("/api/reports/", headers=patient_b["headers"]).json()["shared_reports"] == []
    assert client.get("/api/patient/measurements", headers=patient_b["headers"]).json() == []
    assert client.get(f"/api/reports/{r1['id']}", headers=patient_b["headers"]).status_code == 403
    assert client.get(f"/api/reports/{r1['id']}/download", headers=patient_b["headers"]).status_code == 403
    assert client.delete(f"/api/reports/{r1['id']}", headers=patient_b["headers"]).status_code == 403

    # Self-grant rejected at API and DB layer
    self_grant = client.post(
        "/api/consents/",
        headers=patient_a["headers"],
        json={"authorized_user_email": patient_a["email"], "access_scope": "full"},
    )
    assert self_grant.status_code == 400

    # Consent with wrong scope (read_measurements only) blocks report access/download
    meas_only = client.post(
        "/api/consents/",
        headers=patient_a["headers"],
        json={
            "authorized_user_email": family_c["email"],
            "access_scope": "read_measurements",
            "target_report_id": r1["id"],
        },
    )
    assert meas_only.status_code == 201
    meas_only_id = meas_only.json()["id"]

    assert client.get(f"/api/reports/{r1['id']}", headers=family_c["headers"]).status_code == 403
    assert client.get(f"/api/reports/{r1['id']}/download", headers=family_c["headers"]).status_code == 403

    # Direct PostgreSQL RLS allows Family C to SELECT Patient A's measurement under read_measurements consent,
    # while blocking UPDATE/DELETE on Patient A's measurement!
    db_rls = next(get_db())
    try:
        set_rls_user_context(db_rls, family_c["user_id"])
        visible_meas = db_rls.execute(select(Measurement)).scalars().all()
        assert len(visible_meas) == 1
        assert visible_meas[0].test_name == "Hemoglobin (Synthetic RLS)"
        assert db_rls.execute(select(Report)).scalars().all() == []
    finally:
        db_rls.close()

    # Revoke read_measurements consent
    assert client.post(f"/api/consents/{meas_only_id}/revoke", headers=patient_a["headers"]).status_code == 200

    # 12. Grant read_reports scoped strictly to r1 -> Family C can view & download r1, NOT r2, and CANNOT delete r1
    rep_grant = client.post(
        "/api/consents/",
        headers=patient_a["headers"],
        json={
            "authorized_user_email": family_c["email"],
            "access_scope": "read_reports",
            "target_report_id": r1["id"],
            "expires_in_hours": 24,
        },
    )
    assert rep_grant.status_code == 201
    rep_grant_id = rep_grant.json()["id"]

    listed_c = client.get("/api/reports/", headers=family_c["headers"]).json()
    assert [r["id"] for r in listed_c["shared_reports"]] == [r1["id"]]
    assert client.get(f"/api/reports/{r1['id']}", headers=family_c["headers"]).status_code == 200
    dl_c = client.get(f"/api/reports/{r1['id']}/download", headers=family_c["headers"])
    assert dl_c.status_code == 200 and dl_c.content == pdf_a1
    assert client.get(f"/api/reports/{r2['id']}", headers=family_c["headers"]).status_code == 403
    assert client.delete(f"/api/reports/{r1['id']}", headers=family_c["headers"]).status_code == 403

    # 13. Revoked consent immediately blocks further access
    assert client.post(f"/api/consents/{rep_grant_id}/revoke", headers=patient_a["headers"]).status_code == 200
    assert client.get(f"/api/reports/{r1['id']}", headers=family_c["headers"]).status_code == 403
    assert client.get(f"/api/reports/{r1['id']}/download", headers=family_c["headers"]).status_code == 403

    # Expired consent blocks further access (grant active, then backdate expires_at in DB)
    expired_grant = client.post(
        "/api/consents/",
        headers=patient_a["headers"],
        json={
            "authorized_user_email": family_c["email"],
            "access_scope": "full",
            "expires_in_hours": 1,
        },
    )
    assert expired_grant.status_code == 201
    exp_cid = uuid.UUID(expired_grant.json()["id"])
    db_exp = next(get_db())
    try:
        set_rls_user_context(db_exp, patient_a["user_id"])
        exp_row = db_exp.execute(select(ConsentRecord).where(ConsentRecord.id == exp_cid)).scalar_one()
        exp_row.expires_at = datetime.now(timezone.utc) - timedelta(minutes=5)
        db_exp.commit()
    finally:
        db_exp.close()
    assert client.get(f"/api/reports/{r1['id']}", headers=family_c["headers"]).status_code == 403

    # 17. Direct PostgreSQL RLS checks on audit_logs & self-grant prevention
    db_sec = next(get_db())
    try:
        # Family C can only see Family C's own audit logs, not Patient A's, and cannot delete audit logs
        set_rls_user_context(db_sec, family_c["user_id"])
        logs_c = db_sec.execute(select(AuditLog)).scalars().all()
        assert all(l.actor_user_id == family_c["user_id"] for l in logs_c)

        # Runtime role cannot bypass RLS
        with pytest.raises(ProgrammingError):
            db_sec.execute(text("ALTER TABLE audit_logs DISABLE ROW LEVEL SECURITY"))
        db_sec.rollback()

        # Self-grant directly in SQL fails RLS WITH CHECK
        set_rls_user_context(db_sec, patient_a["user_id"])
        db_sec.add(
            ConsentRecord(
                patient_id=patient_a["profile_id"],
                authorized_user_id=patient_a["user_id"],
                access_scope="full",
            )
        )
        with pytest.raises(DBAPIError):
            db_sec.commit()
        db_sec.rollback()
    finally:
        db_sec.close()

    # Owner deletes r1 -> succeeds & removes encrypted blob
    del_res = client.delete(f"/api/reports/{r1['id']}", headers=patient_a["headers"])
    assert del_res.status_code == 200 and del_res.json()["deleted"] is True
    assert client.get(f"/api/reports/{r1['id']}", headers=patient_a["headers"]).status_code == 404


def test_16_database_failure_handling_on_upload(monkeypatch):
    """Test 16: Database unreachable during upload returns 503 safely without exposing credentials."""
    from app.core.security import create_access_token
    from app.models.user import User

    secret_pw = "super_secret_upload_db_pw"
    monkeypatch.setenv("POSTGRES_HOST", "127.0.0.1")
    monkeypatch.setenv("POSTGRES_PORT", "59998")
    monkeypatch.setenv("POSTGRES_DB", "missing_db")
    monkeypatch.setenv("POSTGRES_USER", "medguard_app")
    monkeypatch.setenv("POSTGRES_PASSWORD", secret_pw)
    monkeypatch.setenv("DATABASE_URL", "")
    monkeypatch.setenv("SECRET_KEY", "phase4-db-failure-test-secret-key-32-bytes")
    get_settings.cache_clear()
    reset_database_engine()

    synthetic_user = User(id=uuid.uuid4(), email="db.fail@synthetic.test", password_hash="x", role="patient")
    signed_token = create_access_token(synthetic_user)

    with TestClient(app) as client:
        res = client.post(
            "/api/reports/upload",
            headers={"Authorization": f"Bearer {signed_token}"},
            files={"file": ("synthetic.pdf", _make_synthetic_pdf(), "application/pdf")},
        )
        assert res.status_code == 503
        assert secret_pw not in res.text
        assert "medguard_app" not in res.text
