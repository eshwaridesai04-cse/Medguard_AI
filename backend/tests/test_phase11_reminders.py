import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import quote_plus, unquote, urlparse

import psycopg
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
from app.models.reminder import Reminder


def _load_privileged_pg_parts() -> tuple[str, int, str, str]:
    env_path = Path(__file__).resolve().parents[1] / ".env"
    if not env_path.exists():
        pytest.skip("backend/.env not present; skipping live PostgreSQL Phase 11 reminder tests.")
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
def pg_phase11_env():
    host, port, admin_user, admin_pw = _load_privileged_pg_parts()
    suffix = uuid.uuid4().hex[:8]
    test_db = f"medguard_p11_test_{suffix}"
    test_role = f"medguard_p11_role_{suffix}"
    test_role_pw = f"P11Test!{suffix}92"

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
def phase11_client(pg_phase11_env, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", pg_phase11_env["runtime_url"])
    monkeypatch.setenv("MIGRATION_DATABASE_URL", pg_phase11_env["admin_url"])
    monkeypatch.setenv("SECRET_KEY", "Phase11SecretKeyForJwtSigningVerification1234567890")
    monkeypatch.setenv("RATE_LIMIT_LOGIN_MAX_ATTEMPTS", "25")
    get_settings.cache_clear()
    reset_database_engine()

    with TestClient(app) as client:
        yield client

    get_settings.cache_clear()
    reset_database_engine()


def _register_and_login(client: TestClient, *, email: str, full_name: str) -> tuple[str, uuid.UUID]:
    password = "StrongReminderPass!91"
    reg = client.post(
        "/api/auth/register",
        json={
            "email": email,
            "password": password,
            "full_name": full_name,
            "preferred_language": "en",
        },
    )
    assert reg.status_code == 201, reg.text
    user_id = uuid.UUID(reg.json()["user"]["id"])

    login = client.post("/api/auth/login", json={"email": email, "password": password})
    assert login.status_code == 200, login.text
    return login.json()["access_token"], user_id


def test_reminders_auth_crud_isolation_rls_and_prescription_guard(phase11_client: TestClient) -> None:
    # 1. Unauthenticated requests must be rejected
    assert phase11_client.get("/api/reminders/").status_code == 401
    assert phase11_client.post("/api/reminders/", json={}).status_code == 401

    tok_a, user_a_id = _register_and_login(
        phase11_client, email=f"rem_a_{uuid.uuid4().hex[:6]}@medguard.local", full_name="Patient A"
    )
    tok_b, user_b_id = _register_and_login(
        phase11_client, email=f"rem_b_{uuid.uuid4().hex[:6]}@medguard.local", full_name="Patient B"
    )
    headers_a = {"Authorization": f"Bearer {tok_a}"}
    headers_b = {"Authorization": f"Bearer {tok_b}"}

    # 2. Reject prescription / medication dosage reminders cleanly
    bad_rx = phase11_client.post(
        "/api/reminders/",
        headers=headers_a,
        json={
            "title": "Take 500 mg tablet after dinner",
            "description": "Prescribe antibiotic course twice daily",
            "reminder_type": "general_wellness",
            "scheduled_at": (datetime.now(timezone.utc) + timedelta(days=1)).isoformat(),
        },
    )
    assert bad_rx.status_code == 422

    # 3. Create scheduled reminders for Patient A
    due_soon = (datetime.now(timezone.utc) + timedelta(days=3)).replace(microsecond=0)
    create_resp = phase11_client.post(
        "/api/reminders/",
        headers=headers_a,
        json={
            "title": "Review CBC report with Dr. Rao",
            "description": "Bring January and April lab copies.",
            "reminder_type": "doctor_follow_up",
            "scheduled_at": due_soon.isoformat(),
        },
    )
    assert create_resp.status_code == 201, create_resp.text
    rem_data = create_resp.json()
    rem_id = rem_data["id"]
    assert rem_data["status"] == "scheduled"
    assert rem_data["reminder_type"] == "doctor_follow_up"

    # 4. List & status filtering
    all_a = phase11_client.get("/api/reminders/", headers=headers_a)
    assert all_a.status_code == 200
    assert len(all_a.json()) == 1

    sched_a = phase11_client.get("/api/reminders/?status=scheduled", headers=headers_a)
    assert sched_a.status_code == 200
    assert len(sched_a.json()) == 1

    # 5. Cross-patient isolation (Patient B cannot see, edit, complete, or delete Patient A's reminder)
    assert phase11_client.get("/api/reminders/", headers=headers_b).json() == []
    assert (
        phase11_client.patch(
            f"/api/reminders/{rem_id}",
            headers=headers_b,
            json={"title": "Tampered"},
        ).status_code
        == 403
    )
    assert phase11_client.post(f"/api/reminders/{rem_id}/complete", headers=headers_b).status_code == 403
    assert phase11_client.delete(f"/api/reminders/{rem_id}", headers=headers_b).status_code == 403

    # 6. Verify PostgreSQL RLS blocks direct DB reads by Patient B under NOBYPASSRLS role
    db_gen = get_db()
    db = next(db_gen)
    try:
        set_rls_user_context(db, user_b_id)
        rows_b = db.execute(select(Reminder)).scalars().all()
        assert rows_b == []

        # Audit event for denied attempt must exist under Patient B
        denied_audit = db.execute(
            select(AuditLog).where(
                AuditLog.actor_user_id == user_b_id,
                AuditLog.action == "reminder_access_denied",
                AuditLog.outcome == "denied",
            )
        ).scalars().all()
        assert len(denied_audit) >= 3

        set_rls_user_context(db, user_a_id)
        rows_a = db.execute(select(Reminder)).scalars().all()
        assert len(rows_a) == 1
    finally:
        try:
            next(db_gen)
        except StopIteration:
            pass

    # 7. Patient A updates, completes, and deletes reminder
    upd = phase11_client.patch(
        f"/api/reminders/{rem_id}",
        headers=headers_a,
        json={"title": "Follow-up Lab Recheck", "reminder_type": "lab_recheck"},
    )
    assert upd.status_code == 200
    assert upd.json()["title"] == "Follow-up Lab Recheck"
    assert upd.json()["reminder_type"] == "lab_recheck"

    comp = phase11_client.post(f"/api/reminders/{rem_id}/complete", headers=headers_a)
    assert comp.status_code == 200
    assert comp.json()["status"] == "completed"

    assert phase11_client.get("/api/reminders/?status=scheduled", headers=headers_a).json() == []
    assert len(phase11_client.get("/api/reminders/?status=completed", headers=headers_a).json()) == 1

    dele = phase11_client.delete(f"/api/reminders/{rem_id}", headers=headers_a)
    assert dele.status_code == 200
    assert dele.json()["deleted"] is True
    assert phase11_client.get("/api/reminders/", headers=headers_a).json() == []
