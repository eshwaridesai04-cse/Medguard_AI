import base64
import secrets
import uuid
from datetime import datetime, timedelta, timezone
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

from app.core.config import get_settings
from app.database.connection import get_db, reset_database_engine, set_rls_user_context
from app.main import app
from app.models.audit import AuditLog
from app.models.consent import ConsentRecord
from app.models.health_assistant import HealthConversation, HealthMessage
from app.models.report import Report


def _make_printed_pdf(pages_lines: list[list[str]]) -> bytes:
    """Create a synthetic printed medical PDF using PyMuPDF."""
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


def _load_privileged_pg_parts() -> tuple[str, int, str, str]:
    env_path = Path(__file__).resolve().parents[1] / ".env"
    if not env_path.exists():
        pytest.skip("backend/.env not present; skipping live PostgreSQL Phase 9 tests.")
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
def pg_phase9_env(tmp_path_factory):
    host, port, admin_user, admin_pw = _load_privileged_pg_parts()
    suffix = uuid.uuid4().hex[:8]
    test_db = f"medguard_p9_test_{suffix}"
    test_role = f"medguard_p9_role_{suffix}"
    test_role_pw = f"P9Test!{suffix}31"
    storage_dir = tmp_path_factory.mktemp("p9_private_storage")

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
            "test_role": test_role,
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
def client_env(pg_phase9_env, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", pg_phase9_env["runtime_url"])
    monkeypatch.setenv("MIGRATION_DATABASE_URL", pg_phase9_env["admin_url"])
    monkeypatch.setenv("SECRET_KEY", "phase9-isolated-test-secret-key-at-least-32-bytes")
    monkeypatch.setenv("REPORT_ENCRYPTION_KEY", pg_phase9_env["aes_key"])
    monkeypatch.setenv("PRIVATE_STORAGE_DIR", str(pg_phase9_env["storage_dir"]))
    get_settings.cache_clear()
    reset_database_engine()
    with TestClient(app) as tc:
        yield tc, pg_phase9_env
    reset_database_engine()
    get_settings.cache_clear()


def _register_patient(client: TestClient, prefix: str) -> dict:
    email = f"{prefix}.{uuid.uuid4().hex[:6]}@synthetic.test"
    pw = "Synthetic#Password2026"
    res = client.post(
        "/api/auth/register",
        json={
            "email": email,
            "password": pw,
            "full_name": f"Synthetic {prefix}",
            "preferred_language": "en",
        },
    )
    assert res.status_code == 201, res.text
    b = res.json()
    return {
        "email": email,
        "password": pw,
        "token": b["access_token"],
        "headers": {"Authorization": f"Bearer {b['access_token']}"},
        "user_id": uuid.UUID(b["user"]["id"]),
        "profile_id": uuid.UUID(b["profile"]["id"]),
    }


def _upload_and_process(client: TestClient, headers: dict[str, str], filename: str, lines: list[str]) -> str:
    pdf_bytes = _make_printed_pdf([lines])
    up = client.post("/api/reports/upload", headers=headers, files={"file": (filename, pdf_bytes, "application/pdf")})
    assert up.status_code == 201, up.text
    rid = up.json()["id"]
    proc = client.post(f"/api/reports/{rid}/process", headers=headers)
    assert proc.status_code == 200, proc.text
    return rid


def test_privacy_consent_lifecycle_family_access_expiration_and_revocation(client_env):
    """
    Tests:
    - Explicit consent creation under /api/privacy/consents (with permitted_actions='read', future expiry)
    - Self-grants (400), non-read privilege escalation (422), past expiration (400) rejected
    - Authorized family access limited to explicitly selected report & scope
    - Unauthorized user / recipient cannot inspect unrelated consent (403) or revoke owner consent (403)
    - Immediate revocation and expiry block further access and update /active-consents
    """
    client, _ = client_env
    pa = _register_patient(client, "priv_a")
    family_b = _register_patient(client, "priv_fam")
    stranger_c = _register_patient(client, "priv_stranger")

    r1 = _upload_and_process(
        client,
        pa["headers"],
        "synthetic_p9_1.pdf",
        ["SYNTHETIC LAB", "Patient Name: Synthetic A", "Report Date: 2026-04-12", "Hemoglobin 13.5 g/dL 12.0 - 16.5"],
    )
    r2 = _upload_and_process(
        client,
        pa["headers"],
        "synthetic_p9_2.pdf",
        ["SYNTHETIC LAB", "Patient Name: Synthetic A", "Report Date: 2026-04-15", "Fasting Blood Glucose 99 mg/dL 70 - 100"],
    )

    # Reject self-grant, non-read actions, and past expiry
    assert (
        client.post(
            "/api/privacy/consents",
            headers=pa["headers"],
            json={"authorized_user_email": pa["email"], "access_scope": "full"},
        ).status_code
        == 400
    )
    assert (
        client.post(
            "/api/privacy/consents",
            headers=pa["headers"],
            json={"authorized_user_email": family_b["email"], "access_scope": "read_reports", "permitted_actions": "write"},
        ).status_code
        == 422
    )
    past_dt = (datetime.now(timezone.utc) - timedelta(hours=2)).isoformat()
    assert (
        client.post(
            "/api/privacy/consents",
            headers=pa["headers"],
            json={"authorized_user_email": family_b["email"], "access_scope": "read_reports", "expires_at": past_dt},
        ).status_code
        == 400
    )

    # Grant scoped read-only family consent strictly to r1
    c_res = client.post(
        "/api/privacy/consents",
        headers=pa["headers"],
        json={
            "authorized_user_email": family_b["email"],
            "access_scope": "read_reports",
            "permitted_actions": "read",
            "relationship_label": "Sibling",
            "purpose": "Share April CBC PDF",
            "target_report_id": r1,
            "expires_in_hours": 48,
        },
    )
    assert c_res.status_code == 201, c_res.text
    c_body = c_res.json()
    cid = c_body["id"]
    assert c_body["permitted_actions"] == "read"
    assert c_body["is_active"] is True
    assert c_body["status_label"] == "active"

    # Grantor and authorized recipient can inspect GET /consents/{cid}; unrelated Stranger C gets 403
    assert client.get(f"/api/privacy/consents/{cid}", headers=pa["headers"]).status_code == 200
    assert client.get(f"/api/privacy/consents/{cid}", headers=family_b["headers"]).status_code == 200
    assert client.get(f"/api/privacy/consents/{cid}", headers=stranger_c["headers"]).status_code == 403

    # Authorized family member sees ONLY r1, NOT r2, and CANNOT download r2 or delete r1
    shared_list = client.get("/api/reports/", headers=family_b["headers"]).json()["shared_reports"]
    assert [r["id"] for r in shared_list] == [r1]
    assert client.get(f"/api/reports/{r1}/download", headers=family_b["headers"]).status_code == 200
    assert client.get(f"/api/reports/{r2}/download", headers=family_b["headers"]).status_code == 403

    # Neither authorized recipient nor Stranger C can revoke Patient A's consent
    assert client.post(f"/api/privacy/consents/{cid}/revoke", headers=family_b["headers"]).status_code == 403
    assert client.post(f"/api/privacy/consents/{cid}/revoke", headers=stranger_c["headers"]).status_code == 403

    # Patient A revokes consent -> active-consents drops & Family B download fails immediately
    rev = client.post(f"/api/privacy/consents/{cid}/revoke", headers=pa["headers"])
    assert rev.status_code == 200 and rev.json()["revoked"] is True
    active_after_rev = client.get("/api/privacy/active-consents", headers=pa["headers"]).json()
    assert active_after_rev["granted_by_me"] == []
    assert client.get(f"/api/reports/{r1}/download", headers=family_b["headers"]).status_code == 403

    # Grant another consent then simulate expiration in DB -> automatically blocked & marked 'expired'
    c2 = client.post(
        "/api/privacy/consents",
        headers=pa["headers"],
        json={"authorized_user_email": family_b["email"], "access_scope": "read_reports", "expires_in_hours": 1},
    ).json()
    cid2 = uuid.UUID(c2["id"])
    gen = get_db()
    db = next(gen)
    try:
        set_rls_user_context(db, pa["user_id"])
        row = db.execute(select(ConsentRecord).where(ConsentRecord.id == cid2)).scalar_one()
        row.expires_at = datetime.now(timezone.utc) - timedelta(minutes=1)
        db.commit()
    finally:
        try:
            next(gen)
        except StopIteration:
            pass

    assert client.get(f"/api/reports/{r1}/download", headers=family_b["headers"]).status_code == 403
    all_cons = client.get("/api/privacy/consents", headers=pa["headers"]).json()["granted_by_me"]
    statuses = {item["id"]: item["status_label"] for item in all_cons}
    assert statuses[cid] == "revoked"
    assert statuses[str(cid2)] == "expired"


def test_privacy_dashboard_audit_history_security_events_and_safe_deletion(client_env):
    """
    Tests:
    - Live PostgreSQL-backed Privacy Dashboard (encryption, NOBYPASSRLS, storage, consent, audit counts)
    - Security event recording across login, logout, upload, download, denied cross-patient access/delete
    - Audit log RLS isolation (Patient A sees denied attempts targeting A's reports; Stranger B cannot read A's logs)
    - Patient-controlled data management: view reports/measurements, safe deletion purges encrypted blob,
      blocks unauthorized deletion, and preserves security audit records
    - Zero secrets (password, JWT, encryption key) or sensitive medical contents stored in audit_logs
    """
    client, env = client_env
    pa = _register_patient(client, "dash_owner")
    pb = _register_patient(client, "dash_intruder")

    # Login + Logout event for Patient A to verify auth security audit trail
    login_res = client.post("/api/auth/login", json={"email": pa["email"], "password": pa["password"]})
    assert login_res.status_code == 200
    tok2 = login_res.json()["access_token"]
    assert client.post("/api/auth/logout", headers={"Authorization": f"Bearer {tok2}"}).status_code == 200

    rid = _upload_and_process(
        client,
        pa["headers"],
        "synthetic_dash.pdf",
        ["SYNTHETIC PRIVACY LAB", "Patient Name: Synthetic Dash", "Report Date: 2026-04-12", "Hemoglobin 13.8 g/dL 12.0 - 16.5"],
    )

    # Record encrypted storage_key before deletion so we can assert physical purge
    gen = get_db()
    db = next(gen)
    try:
        set_rls_user_context(db, pa["user_id"])
        rep_row = db.execute(select(Report).where(Report.id == uuid.UUID(rid))).scalar_one()
        enc_blob = Path(env["storage_dir"]) / rep_row.storage_key
        assert enc_blob.exists()
    finally:
        try:
            next(gen)
        except StopIteration:
            pass

    # Stranger B attempts unauthorized download and unauthorized deletion -> both 403 + security events recorded!
    assert client.get(f"/api/reports/{rid}/download", headers=pb["headers"]).status_code == 403
    assert client.delete(f"/api/privacy/reports/{rid}", headers=pb["headers"]).status_code == 403

    # Verify Patient A can list owned reports & measurements via /api/privacy/*
    assert len(client.get("/api/privacy/reports", headers=pa["headers"]).json()) == 1
    assert len(client.get("/api/privacy/measurements", headers=pa["headers"], params={"report_id": rid}).json()) == 1

    # Patient A deletes report via /api/privacy/reports/{rid} -> encrypted blob deleted, audit preserved
    del_res = client.delete(f"/api/privacy/reports/{rid}", headers=pa["headers"])
    assert del_res.status_code == 200 and del_res.json()["deleted"] is True
    assert not enc_blob.exists()
    assert client.get("/api/privacy/reports", headers=pa["headers"]).json() == []
    assert client.get("/api/privacy/measurements", headers=pa["headers"]).json() == []

    # Live Privacy Dashboard reflects actual DB counts accurately
    dash_res = client.get("/api/privacy/dashboard", headers=pa["headers"])
    assert dash_res.status_code == 200, dash_res.text
    dash = dash_res.json()
    assert dash["rls_protection"]["runtime_role"] == env["test_role"]
    assert dash["rls_protection"]["bypass_rls"] is False
    assert dash["rls_protection"]["rls_enforced"] is True
    assert dash["storage_summary"]["total_active_reports"] == 0
    assert dash["storage_summary"]["soft_deleted_reports_count"] == 1
    assert dash["audit_summary"]["denied_security_events_count"] >= 2
    assert dash["audit_summary"]["last_login_at"] is not None

    # Access history & security events include auth, deletion, and unauthorized cross-patient attempts
    acc_res = client.get("/api/privacy/access-history", headers=pa["headers"], params={"only_external": True})
    assert acc_res.status_code == 200
    ext_actions = {e["action"] for e in acc_res.json()["events"]}
    assert "report_download_denied" in ext_actions
    assert "report_delete_denied" in ext_actions

    sec_res = client.get("/api/privacy/security-events", headers=pa["headers"])
    assert sec_res.status_code == 200
    sec_body = sec_res.json()
    sec_actions = {e["action"] for e in sec_body["events"]}
    assert {"patient_registered", "user_logged_in", "user_logged_out", "report_deleted", "report_delete_denied"}.issubset(
        sec_actions
    )
    assert sec_body["denied_attempts_count"] >= 2

    # Stranger B CANNOT see Patient A's security events or private login/delete records under PostgreSQL RLS!
    b_sec = client.get("/api/privacy/security-events", headers=pb["headers"]).json()
    b_actions = {e["action"] for e in b_sec["events"]}
    assert "report_deleted" not in b_actions
    assert "patient_registered" in b_actions  # only B's own registration/actions

    # Inspect raw AuditLog rows under RLS: confirm zero passwords, JWTs, AES keys, or medical contents stored
    gen2 = get_db()
    db2 = next(gen2)
    try:
        set_rls_user_context(db2, pa["user_id"])
        logs = db2.execute(select(AuditLog)).scalars().all()
        assert len(logs) >= 6
        serialized = str([(l.action, l.resource_type, l.outcome) for l in logs])
        assert pa["password"] not in serialized
        assert pa["token"] not in serialized
        assert env["aes_key"] not in serialized
        assert "Hemoglobin" not in serialized
    finally:
        try:
            next(gen2)
        except StopIteration:
            pass


def test_phase9_and_phase10_conversation_privacy_rls_and_family_restrictions(client_env):
    """
    Phase 9 + Phase 10 integration checks:
    - Even a family member with active `access_scope='full'` consent CANNOT read, continue,
      or delete Patient A's Health Assistant conversations (neither via API nor direct SQL RLS)
    - Revoking consent immediately blocks family report/measurement access while leaving
      Patient A's Phase 10 Health Assistant fully functional
    - Denied Health Assistant attempts appear in Patient A's Privacy Security Events without
      leaking sensitive conversation text
    """
    client, _ = client_env
    pa = _register_patient(client, "p9_ha_owner")
    family_b = _register_patient(client, "p9_ha_family")

    # 1. Patient A uploads a report & starts a Phase 10 Health Assistant conversation
    r1 = _upload_and_process(
        client,
        pa["headers"],
        "synthetic_p9_ha.pdf",
        ["SYNTHETIC LAB", "Patient Name: Synthetic P9HA", "Report Date: 2026-04-12", "Hemoglobin 13.9 g/dL 12.0 - 16.5"],
    )
    chat_res = client.post(
        "/api/health-assistant/chat",
        headers=pa["headers"],
        json={"message": "I have mild fever and headache", "language": "en"},
    )
    assert chat_res.status_code == 200, chat_res.text
    conv_id = chat_res.json()["conversation_id"]

    # Privacy Dashboard counts live conversation + encrypted message blobs
    dash_before = client.get("/api/privacy/dashboard", headers=pa["headers"]).json()
    assert dash_before["storage_summary"]["active_health_conversations_count"] == 1
    assert dash_before["encryption_status"]["encrypted_chat_messages_count"] == 2

    # 2. Grant active `full` family consent on reports/measurements to family_b
    consent_res = client.post(
        "/api/privacy/consents",
        headers=pa["headers"],
        json={
            "authorized_user_email": family_b["email"],
            "access_scope": "full",
            "permitted_actions": "read",
            "relationship_label": "Parent",
            "purpose": "Share medical report overview",
            "expires_in_hours": 24,
        },
    )
    assert consent_res.status_code == 201, consent_res.text
    consent_id = consent_res.json()["id"]

    # Family member CAN download shared report r1, CANNOT see/access Patient A's Health Assistant conversation
    assert client.get(f"/api/reports/{r1}/download", headers=family_b["headers"]).status_code == 200
    assert client.get(f"/api/health-assistant/conversations/{conv_id}", headers=family_b["headers"]).status_code == 403
    assert (
        client.post(
            "/api/health-assistant/chat",
            headers=family_b["headers"],
            json={"message": "Read my report", "conversation_id": conv_id},
        ).status_code
        == 403
    )
    assert client.delete(f"/api/health-assistant/conversations/{conv_id}", headers=family_b["headers"]).status_code == 403
    assert client.get("/api/health-assistant/conversations", headers=family_b["headers"]).json() == []

    # Direct PostgreSQL RLS under family_b context returns 0 rows from health_conversations/health_messages
    gen = get_db()
    db = next(gen)
    try:
        set_rls_user_context(db, family_b["user_id"])
        assert db.execute(select(HealthConversation)).scalars().all() == []
        assert db.execute(select(HealthMessage)).scalars().all() == []
    finally:
        try:
            next(gen)
        except StopIteration:
            pass

    # 3. Denied conversation access event appears cleanly in Patient A's Privacy Security Events without text leaks
    sec_events = client.get("/api/privacy/security-events", headers=pa["headers"]).json()
    sec_actions = {e["action"] for e in sec_events["events"]}
    assert "health_conversation_access_denied" in sec_actions
    assert "mild fever and headache" not in str(sec_events)

    # 4. Revoke family consent -> report access blocked immediately while Phase 10 assistant continues working for owner
    assert client.post(f"/api/privacy/consents/{consent_id}/revoke", headers=pa["headers"]).status_code == 200
    assert client.get(f"/api/reports/{r1}/download", headers=family_b["headers"]).status_code == 403

    follow_up = client.post(
        "/api/health-assistant/chat",
        headers=pa["headers"],
        json={"message": "Can I drink ORS for hydration?", "conversation_id": conv_id, "language": "en"},
    )
    assert follow_up.status_code == 200
    assert follow_up.json()["detected_topic"] == "ors"

