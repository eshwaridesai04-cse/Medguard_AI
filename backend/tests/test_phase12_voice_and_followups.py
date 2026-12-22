import base64
import secrets
import uuid
from pathlib import Path
from urllib.parse import quote_plus, unquote, urlparse

import psycopg
import pymupdf
import pytest
from alembic import command
from alembic.config import Config
from dotenv import dotenv_values
from fastapi.testclient import TestClient
from psycopg import sql
from sqlalchemy import select

from app.ai.followup_extractor import extract_followup_instructions
from app.core.config import get_settings
from app.database.connection import get_db, reset_database_engine, set_rls_user_context
from app.main import app
from app.models.audit import AuditLog
from app.models.reminder import Reminder


def _make_pdf(lines: list[str]) -> bytes:
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    y = 50
    for line in lines:
        page.insert_text((45, y), line, fontsize=11, fontname="helv")
        y += 20
    buf = doc.tobytes()
    doc.close()
    return buf


def _load_privileged_pg_parts() -> tuple[str, int, str, str]:
    env_path = Path(__file__).resolve().parents[1] / ".env"
    if not env_path.exists():
        pytest.skip("backend/.env not present; skipping live PostgreSQL Phase 12 tests.")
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
def pg_phase12_env(tmp_path_factory):
    host, port, admin_user, admin_pw = _load_privileged_pg_parts()
    suffix = uuid.uuid4().hex[:8]
    test_db = f"medguard_p12_test_{suffix}"
    test_role = f"medguard_p12_role_{suffix}"
    test_role_pw = f"P12Test!{suffix}45"
    storage_dir = tmp_path_factory.mktemp("p12_private_storage")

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
            "admin_url": admin_url,
            "runtime_url": runtime_url,
            "storage_dir": str(storage_dir),
            "enc_key": base64.b64encode(secrets.token_bytes(32)).decode("ascii"),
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
def p12_client(pg_phase12_env, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", pg_phase12_env["runtime_url"])
    monkeypatch.setenv("MIGRATION_DATABASE_URL", pg_phase12_env["admin_url"])
    monkeypatch.setenv("SECRET_KEY", "Phase12JwtSecretKeyForAutomatedTesting123456789")
    monkeypatch.setenv("REPORT_ENCRYPTION_KEY", pg_phase12_env["enc_key"])
    monkeypatch.setenv("PRIVATE_STORAGE_DIR", pg_phase12_env["storage_dir"])
    get_settings.cache_clear()
    reset_database_engine()

    with TestClient(app) as client:
        yield client

    get_settings.cache_clear()
    reset_database_engine()


def _register_and_headers(client: TestClient, prefix: str) -> tuple[dict[str, str], uuid.UUID]:
    email = f"{prefix}_{uuid.uuid4().hex[:6]}@medguard.local"
    pw = "StrongP12Pass!2026"
    reg = client.post(
        "/api/auth/register",
        json={"email": email, "password": pw, "full_name": f"Test {prefix}", "preferred_language": "en"},
    )
    assert reg.status_code == 201, reg.text
    return {"Authorization": f"Bearer {reg.json()['access_token']}"}, uuid.UUID(reg.json()["user"]["id"])


def test_followup_extractor_rules_explicit_relative_ambiguous_and_safety():
    text = """
    Report Date: 2026-12-01
    Hemoglobin: 10.2 g/dL (Ref: 12.0 - 16.0)
    Follow-up after 7 days with Dr. Meera Rao in Cardiology.
    Repeat blood test (HbA1c) after 1 month.
    Return for consultation on 2027-01-15.
    Take 500 mg tablet twice daily after food.
    Please follow up soon if discomfort continues.
    """
    items, anchor = extract_followup_instructions(text)
    assert anchor is not None and anchor.isoformat() == "2026-12-01"
    # Should extract 4 explicit follow-ups, NEVER the 500 mg medication line!
    assert len(items) == 4
    assert all("500 mg" not in i.original_instruction for i in items)

    by_test_or_date = {i.resolved_date.date().isoformat() if i.resolved_date else "ambiguous": i for i in items}
    assert "2026-12-08" in by_test_or_date  # 2026-12-01 + 7 days
    assert "2027-01-01" in by_test_or_date  # 2026-12-01 + 1 month
    assert "2027-01-15" in by_test_or_date  # explicit calendar date
    assert "ambiguous" in by_test_or_date   # "follow up soon" -> needs confirmation
    assert by_test_or_date["ambiguous"].needs_confirmation is True
    assert by_test_or_date["2027-01-01"].related_test == "HbA1c"
    assert by_test_or_date["2026-12-08"].doctor_or_department == "Dr. Meera Rao (Cardiology)"


def test_auto_reminders_dedup_voice_multilingual_and_rls_isolation(p12_client: TestClient):
    headers_a, user_a_id = _register_and_headers(p12_client, "p12_a")
    headers_b, user_b_id = _register_and_headers(p12_client, "p12_b")

    # 1. Upload & process report WITH explicit follow-up instructions
    pdf_with_fu = _make_pdf([
        "SYNTHETIC LAB REPORT",
        "Report Date: 2026-12-10",
        "Hemoglobin: 11.4 g/dL (Ref: 12.0 - 16.0)",
        "Glucose: 98 mg/dL (Ref: 70 - 100)",
        "Follow-up with Dr. Nair after 2 weeks.",
        "Repeat HbA1c test on 2027-02-01.",
        "Review soon if fatigue persists.",
    ])
    up1 = p12_client.post(
        "/api/reports/upload",
        headers=headers_a,
        files={"file": ("followup_lab.pdf", pdf_with_fu, "application/pdf")},
    )
    assert up1.status_code == 201, up1.text
    rep1_id = up1.json()["id"]

    proc1 = p12_client.post(f"/api/reports/{rep1_id}/process", headers=headers_a)
    assert proc1.status_code == 200, proc1.text

    # Confirm reminders were auto-created and visible on /api/reminders/
    rems = p12_client.get("/api/reminders/", headers=headers_a)
    assert rems.status_code == 200
    rem_list = rems.json()
    assert len(rem_list) == 3
    assert all(r["source_type"] == "ai_generated" for r in rem_list)
    assert all(r["source_report_id"] == rep1_id for r in rem_list)
    assert any(r["needs_confirmation"] is True and r["display_status"] == "Needs Confirmation" for r in rem_list)
    assert any(r["related_test"] == "HbA1c" for r in rem_list)

    # 2. Re-process the SAME report -> zero duplicates created!
    proc1_again = p12_client.post(f"/api/reports/{rep1_id}/process", headers=headers_a)
    assert proc1_again.status_code == 200
    reextract = p12_client.post(f"/api/reports/{rep1_id}/extract-follow-ups", headers=headers_a)
    assert reextract.status_code == 200
    assert reextract.json()["auto_reminders_created"] == 0
    assert reextract.json()["auto_reminders_reconciled"] == 3
    assert len(p12_client.get("/api/reminders/", headers=headers_a).json()) == 3

    # 3. Upload & process report WITHOUT follow-up instructions -> zero new reminders
    pdf_no_fu = _make_pdf([
        "SYNTHETIC NORMAL LAB",
        "Report Date: 2026-12-11",
        "Hemoglobin: 14.0 g/dL (Ref: 12.0 - 16.0)",
        "Glucose: 88 mg/dL (Ref: 70 - 100)",
    ])
    up2 = p12_client.post(
        "/api/reports/upload",
        headers=headers_a,
        files={"file": ("plain_lab.pdf", pdf_no_fu, "application/pdf")},
    )
    assert up2.status_code == 201
    rep2_id = up2.json()["id"]
    assert p12_client.post(f"/api/reports/{rep2_id}/process", headers=headers_a).status_code == 200
    fu2 = p12_client.get(f"/api/reports/{rep2_id}/follow-up-instructions", headers=headers_a)
    assert fu2.status_code == 200
    assert fu2.json()["reminders"] == []
    assert len(p12_client.get("/api/reminders/", headers=headers_a).json()) == 3

    # 4. Multilingual Voice Assistant summary endpoints (EN, KN, HI)
    for lang, expected_speech in (("en", "en-IN"), ("kn", "kn-IN"), ("hi", "hi-IN")):
        v = p12_client.get(f"/api/reports/{rep1_id}/voice-summary?language={lang}", headers=headers_a)
        assert v.status_code == 200, v.text
        vb = v.json()
        assert vb["language"] == lang
        assert vb["speech_lang"] == expected_speech
        assert len(vb["sentences"]) > 0
        assert len(vb["explanation_sentences"]) >= len(vb["sentences"])
        assert len(vb["follow_up_reminders"]) == 3
        assert vb["notification_message"] is not None

    # 4b. Calendar .ics export (owner succeeds, cross-patient rejected with 403, valid RFC 5545 UID)
    target_rem_id = rem_list[0]["id"]
    ics_res = p12_client.get(f"/api/reminders/{target_rem_id}/calendar.ics", headers=headers_a)
    assert ics_res.status_code == 200, ics_res.text
    assert "text/calendar" in ics_res.headers.get("content-type", "")
    assert "BEGIN:VCALENDAR" in ics_res.text
    assert f"UID:medguard-reminder-{target_rem_id}@medguard.local" in ics_res.text
    assert "END:VEVENT" in ics_res.text
    assert p12_client.get(f"/api/reminders/{target_rem_id}/calendar.ics", headers=headers_b).status_code == 403

    # 5. Cross-patient authorization & RLS isolation
    assert p12_client.get(f"/api/reports/{rep1_id}/voice-summary?language=en", headers=headers_b).status_code == 403
    assert p12_client.get(f"/api/reports/{rep1_id}/follow-up-instructions", headers=headers_b).status_code == 403
    assert p12_client.post(f"/api/reports/{rep1_id}/extract-follow-ups", headers=headers_b).status_code == 403
    assert p12_client.get("/api/reminders/", headers=headers_b).json() == []

    # Verify PostgreSQL RLS hides Patient A's auto-reminders from Patient B & audit log recorded creation
    gen = get_db()
    db = next(gen)
    try:
        set_rls_user_context(db, user_b_id)
        assert db.execute(select(Reminder)).scalars().all() == []

        set_rls_user_context(db, user_a_id)
        assert len(db.execute(select(Reminder)).scalars().all()) == 3
        audits = db.execute(
            select(AuditLog).where(
                AuditLog.actor_user_id == user_a_id,
                AuditLog.action == "auto_reminder_created",
            )
        ).scalars().all()
        assert len(audits) == 3
    finally:
        try:
            next(gen)
        except StopIteration:
            pass
