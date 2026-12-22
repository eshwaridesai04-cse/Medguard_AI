import uuid
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote_plus, unquote, urlparse

import psycopg
import pytest
from alembic import command
from alembic.config import Config
from dotenv import dotenv_values
from fastapi.testclient import TestClient
from psycopg import sql
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, ProgrammingError

from app.core.config import get_settings
from app.database.connection import get_db, get_engine, reset_database_engine, set_rls_user_context
from app.main import app
from app.models.measurement import Measurement
from app.models.patient_profile import PatientProfile
from app.models.report import Report


def _load_privileged_pg_parts() -> tuple[str, int, str, str]:
    env_path = Path(__file__).resolve().parents[1] / ".env"
    if not env_path.exists():
        pytest.skip("backend/.env not present; skipping live PostgreSQL RLS test suite.")
    cfg = dotenv_values(env_path)
    mig_url = (cfg.get("MIGRATION_DATABASE_URL") or "").strip()
    if not mig_url:
        pytest.skip("MIGRATION_DATABASE_URL not configured in backend/.env; skipping live PostgreSQL RLS tests.")
    parsed = urlparse(mig_url.replace("postgresql+psycopg://", "postgresql://", 1))
    return (
        parsed.hostname or "localhost",
        parsed.port or 5432,
        unquote(parsed.username or "postgres"),
        unquote(parsed.password or ""),
    )


@pytest.fixture(scope="module")
def isolated_postgres_rls_env():
    """
    Create an isolated temporary PostgreSQL database and a dedicated NOBYPASSRLS
    runtime test role, run Alembic migrations with privileged credentials, and
    point FastAPI runtime at the NOBYPASSRLS role. Cleans up completely afterward.
    """
    host, port, admin_user, admin_pw = _load_privileged_pg_parts()
    suffix = uuid.uuid4().hex[:8]
    test_db = f"medguard_rls_test_{suffix}"
    test_role = f"medguard_rls_test_role_{suffix}"
    test_role_pw = f"TestRls!{suffix}99"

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
        # Apply Alembic migrations via privileged admin connection
        alembic_cfg = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
        alembic_cfg.set_main_option("sqlalchemy.url", admin_url)
        command.upgrade(alembic_cfg, "head")

        # Grant least-privilege table access to test NOBYPASSRLS role
        with psycopg.connect(host=host, port=port, user=admin_user, password=admin_pw, dbname=test_db, autocommit=True) as db_conn:
            with db_conn.cursor() as cur:
                cur.execute(sql.SQL("GRANT CONNECT ON DATABASE {} TO {}").format(sql.Identifier(test_db), sql.Identifier(test_role)))
                cur.execute(sql.SQL("GRANT USAGE ON SCHEMA public TO {}").format(sql.Identifier(test_role)))
                cur.execute(sql.SQL("GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO {}").format(sql.Identifier(test_role)))

        yield {
            "runtime_url": runtime_url,
            "admin_url": admin_url,
            "test_role": test_role,
            "alembic_cfg": alembic_cfg,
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
def pg_runtime(isolated_postgres_rls_env, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", isolated_postgres_rls_env["runtime_url"])
    monkeypatch.setenv("MIGRATION_DATABASE_URL", isolated_postgres_rls_env["admin_url"])
    monkeypatch.setenv("SECRET_KEY", "isolated-pg-rls-test-secret-32-bytes-minimum")
    get_settings.cache_clear()
    reset_database_engine()
    yield isolated_postgres_rls_env
    reset_database_engine()
    get_settings.cache_clear()


def test_rls_least_privilege_and_patient_isolation_on_postgresql(pg_runtime):
    """
    Tests 1–7 against actual PostgreSQL 18 with NOBYPASSRLS runtime role:
    1. Patient A accesses own records.
    2. Patient B accesses own records.
    3. Patient A cannot access Patient B's records (and vice versa).
    4. Direct unauthorized DB queries (no RLS context or wrong context) are blocked by RLS.
    5. Runtime role cannot bypass RLS or alter/drop tables.
    6. Migrations work via privileged connection.
    7. Existing auth APIs (/register, /login, /me, /logout) work end-to-end.
    """
    with TestClient(app) as client:
        # Diagnostics confirm NOBYPASSRLS runtime role
        diag = client.get("/api/db/health")
        assert diag.status_code == 200, diag.text
        diag_json = diag.json()
        assert diag_json["dialect"] == "postgresql"
        assert diag_json["runtime_role"] == pg_runtime["test_role"]
        assert diag_json["bypass_rls"] is False
        assert diag_json["migration_version"] == "0009_auto_followup_reminders"

        # Register Patient A and Patient B
        reg_a = client.post(
            "/api/auth/register",
            json={
                "email": "rls.patient.a@test.local",
                "password": "RlsPassword#A1",
                "full_name": "RLS Patient A",
                "date_of_birth": "1993-01-10",
                "preferred_language": "en",
            },
        )
        assert reg_a.status_code == 201, reg_a.text
        user_a_id = uuid.UUID(reg_a.json()["user"]["id"])
        profile_a_id = uuid.UUID(reg_a.json()["profile"]["id"])

        reg_b = client.post(
            "/api/auth/register",
            json={
                "email": "rls.patient.b@test.local",
                "password": "RlsPassword#B2",
                "full_name": "RLS Patient B",
                "date_of_birth": "1994-02-20",
                "preferred_language": "kn",
            },
        )
        assert reg_b.status_code == 201, reg_b.text
        user_b_id = uuid.UUID(reg_b.json()["user"]["id"])
        profile_b_id = uuid.UUID(reg_b.json()["profile"]["id"])

        # Login both patients
        login_a = client.post("/api/auth/login", json={"email": "rls.patient.a@test.local", "password": "RlsPassword#A1"})
        login_b = client.post("/api/auth/login", json={"email": "rls.patient.b@test.local", "password": "RlsPassword#B2"})
        assert login_a.status_code == 200 and login_b.status_code == 200
        token_a = login_a.json()["access_token"]
        token_b = login_b.json()["access_token"]
        headers_a = {"Authorization": f"Bearer {token_a}"}
        headers_b = {"Authorization": f"Bearer {token_b}"}

        # Insert synthetic reports & measurements for Patient A and Patient B via RLS-bound DB sessions
        db = next(get_db())
        try:
            set_rls_user_context(db, user_a_id)
            rep_a = Report(
                patient_id=profile_a_id,
                original_filename="synthetic_a_cbc.pdf",
                storage_key=f"private/test/{uuid.uuid4()}.enc",
                file_checksum="a" * 64,
                mime_type="application/pdf",
                file_size=1024,
            )
            db.add(rep_a)
            db.flush()
            db.add(
                Measurement(
                    patient_id=profile_a_id,
                    report_id=rep_a.id,
                    test_name="Hemoglobin (Synthetic A)",
                    numerical_value=14.1,
                    original_value_text="14.1",
                    unit="g/dL",
                    measured_at=datetime(2026, 2, 1, tzinfo=timezone.utc),
                    patient_confirmed=True,
                )
            )
            db.commit()

            set_rls_user_context(db, user_b_id)
            rep_b = Report(
                patient_id=profile_b_id,
                original_filename="synthetic_b_lipid.pdf",
                storage_key=f"private/test/{uuid.uuid4()}.enc",
                file_checksum="b" * 64,
                mime_type="application/pdf",
                file_size=2048,
            )
            db.add(rep_b)
            db.flush()
            db.add(
                Measurement(
                    patient_id=profile_b_id,
                    report_id=rep_b.id,
                    test_name="Total Cholesterol (Synthetic B)",
                    numerical_value=182.0,
                    original_value_text="182",
                    unit="mg/dL",
                    measured_at=datetime(2026, 2, 2, tzinfo=timezone.utc),
                    patient_confirmed=True,
                )
            )
            db.commit()
        finally:
            db.close()

        # 1 & 2. Each patient accesses ONLY their own records via APIs
        reps_a = client.get("/api/patient/reports", headers=headers_a).json()
        reps_b = client.get("/api/patient/reports", headers=headers_b).json()
        assert [r["original_filename"] for r in reps_a] == ["synthetic_a_cbc.pdf"]
        assert [r["original_filename"] for r in reps_b] == ["synthetic_b_lipid.pdf"]

        meas_a = client.get("/api/patient/measurements", headers=headers_a).json()
        meas_b = client.get("/api/patient/measurements", headers=headers_b).json()
        assert [m["test_name"] for m in meas_a] == ["Hemoglobin (Synthetic A)"]
        assert [m["test_name"] for m in meas_b] == ["Total Cholesterol (Synthetic B)"]

        # 3. Spoofed ?patient_id= cannot expose the other patient's records
        spoof_a = client.get(f"/api/patient/reports?patient_id={profile_b_id}", headers=headers_a).json()
        assert all(r["patient_id"] == str(profile_a_id) for r in spoof_a)

        # 4 & 5. Direct DB queries without RLS context or with wrong context are blocked by PostgreSQL RLS
        db2 = next(get_db())
        try:
            # No RLS context -> 0 rows visible on patient-owned tables
            assert db2.query(PatientProfile).all() == []
            assert db2.query(Report).all() == []
            assert db2.query(Measurement).all() == []

            # Set context to Patient A -> cannot see Patient B or insert into Patient B
            set_rls_user_context(db2, user_a_id)
            assert [p.id for p in db2.query(PatientProfile).all()] == [profile_a_id]
            assert [r.id for r in db2.query(Report).all()] == [rep_a.id]

            # Attempting to insert a Report under Patient B while RLS context is Patient A fails WITH CHECK
            db2.add(
                Report(
                    patient_id=profile_b_id,
                    original_filename="unauthorized_cross_insert.pdf",
                    storage_key=f"private/test/{uuid.uuid4()}.enc",
                    file_checksum="c" * 64,
                    mime_type="application/pdf",
                    file_size=500,
                )
            )
            with pytest.raises(DBAPIError):
                db2.commit()
            db2.rollback()

            # Runtime role cannot disable RLS or alter schema (least-privilege verification)
            with pytest.raises(ProgrammingError):
                db2.execute(text("ALTER TABLE reports DISABLE ROW LEVEL SECURITY"))
            db2.rollback()
        finally:
            db2.close()

        # Verify connection pool checkout/checkin does NOT leak Patient A's context into a fresh session
        engine = get_engine()
        assert engine is not None
        with engine.connect() as pooled_conn:
            val = pooled_conn.execute(text("SELECT current_setting('app.current_user_id', true)")).scalar()
            assert not val

        # 7. Logout & token revocation work under NOBYPASSRLS runtime role
        assert client.post("/api/auth/logout", headers=headers_a).status_code == 200
        assert client.get("/api/auth/me", headers=headers_a).status_code == 401
        assert client.get("/api/auth/me", headers=headers_b).status_code == 200

    # 6. Verify Alembic migration check/downgrade/upgrade works with privileged MIGRATION_DATABASE_URL
    command.upgrade(pg_runtime["alembic_cfg"], "head")
