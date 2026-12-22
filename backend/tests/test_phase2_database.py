import uuid
from datetime import date, datetime, timezone
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import event, inspect, select, text
from sqlalchemy.exc import IntegrityError

from app.core.config import get_settings
from app.database.connection import get_engine, get_db, reset_database_engine
from app.main import app
from app.models.audit import AuditLog
from app.models.measurement import Measurement
from app.models.patient_profile import PatientProfile
from app.models.report import Report
from app.models.user import User


@pytest.fixture()
def isolated_migrated_db(tmp_path: Path, monkeypatch):
    """
    Create an isolated temporary test database with Alembic migrations applied.
    Never connects to or modifies any production database.
    """
    for var in (
        "DATABASE_URL",
        "POSTGRES_HOST",
        "POSTGRES_PORT",
        "POSTGRES_DB",
        "POSTGRES_USER",
        "POSTGRES_PASSWORD",
    ):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setattr(
        "app.core.config.Settings.model_config",
        {**get_settings().model_config, "env_file": None},
    )

    test_db_url = f"sqlite:///{(tmp_path / 'test_phase2.db').as_posix()}"
    monkeypatch.setenv("DATABASE_URL", test_db_url)
    monkeypatch.setenv("SECRET_KEY", "test-only-secret-key-at-least-32-bytes-long")
    get_settings.cache_clear()
    reset_database_engine()

    engine = get_engine()
    assert engine is not None

    # Enable SQLite foreign-key enforcement so FK constraint tests match PostgreSQL behavior
    @event.listens_for(engine, "connect")
    def _enable_sqlite_fks(dbapi_conn, _conn_record):
        cursor = dbapi_conn.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    alembic_cfg = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    alembic_cfg.set_main_option("sqlalchemy.url", test_db_url)
    command.upgrade(alembic_cfg, "head")

    yield engine

    get_settings.cache_clear()
    reset_database_engine()


def _register_and_create_profile(
    client: TestClient, *, email: str, dob: str, gender: str, lang: str = "en"
) -> tuple[str, dict, dict]:
    reg = client.post(
        "/api/auth/register",
        json={
            "email": email,
            "password": "TestPassword123!",
            "full_name": "Synthetic Test Patient",
            "date_of_birth": dob,
            "preferred_language": lang,
        },
    )
    assert reg.status_code == 201, reg.text
    token = reg.json()["access_token"]
    user_data = reg.json()["user"]
    headers = {"Authorization": f"Bearer {token}"}

    prof = client.post(
        "/api/patient/profile",
        headers=headers,
        json={"date_of_birth": dob, "gender": gender, "preferred_language": lang},
    )
    assert prof.status_code in (200, 201), prof.text
    return token, user_data, prof.json()


def test_1_and_2_database_connection_and_alembic_tables(isolated_migrated_db):
    """Test 1 & 2: Database connection succeeds and Alembic creates all 11 Phase 2 tables."""
    with isolated_migrated_db.connect() as conn:
        assert conn.execute(text("SELECT 1")).scalar() == 1

    inspector = inspect(isolated_migrated_db)
    tables = set(inspector.get_table_names())
    assert {
        "users",
        "patient_profiles",
        "reports",
        "report_extractions",
        "measurements",
        "verification_results",
        "verification_evidence",
        "consent_records",
        "family_access",
        "reminders",
        "audit_logs",
    }.issubset(tables)


def test_3_and_4_user_and_patient_profile_creation(isolated_migrated_db):
    """Test 3 & 4: User registration (Argon2id + UUID) and PatientProfile creation & retrieval."""
    with TestClient(app) as client:
        token, user_data, profile_data = _register_and_create_profile(
            client,
            email="synthetic.patient.a@test.local",
            dob="1995-04-12",
            gender="female",
            lang="kn",
        )
        assert uuid.UUID(user_data["id"])
        assert uuid.UUID(profile_data["id"])
        assert profile_data["user_id"] == user_data["id"]
        assert profile_data["preferred_language"] == "kn"

        get_prof = client.get(
            "/api/patient/profile",
            headers={"Authorization": f"Bearer {token}"},
        )
        assert get_prof.status_code == 200
        assert get_prof.json()["id"] == profile_data["id"]


def test_5_and_6_report_and_measurement_storage_and_history(isolated_migrated_db):
    """Test 5 & 6: Report metadata and Measurement records persist and query via owned APIs."""
    with TestClient(app) as client:
        token, _, profile_data = _register_and_create_profile(
            client,
            email="synthetic.patient.records@test.local",
            dob="1992-08-20",
            gender="male",
        )
        headers = {"Authorization": f"Bearer {token}"}
        patient_uuid = uuid.UUID(profile_data["id"])

        # Store synthetic test report metadata & measurement via SQLAlchemy session
        db = next(get_db())
        try:
            report = Report(
                patient_id=patient_uuid,
                original_filename="synthetic_test_cbc.pdf",
                storage_key=f"private/test/{uuid.uuid4()}.enc",
                file_checksum="a" * 64,
                mime_type="application/pdf",
                file_size=20480,
                processing_status="extracted",
            )
            db.add(report)
            db.commit()
            db.refresh(report)

            # Also insert a soft-deleted report to verify it is excluded from API queries
            deleted_report = Report(
                patient_id=patient_uuid,
                original_filename="synthetic_deleted.pdf",
                storage_key=f"private/test/{uuid.uuid4()}.enc",
                file_checksum="b" * 64,
                mime_type="application/pdf",
                file_size=1024,
                processing_status="uploaded",
                deleted_at=datetime.now(timezone.utc),
            )
            db.add(deleted_report)

            measurement = Measurement(
                patient_id=patient_uuid,
                report_id=report.id,
                test_name="Hemoglobin (Synthetic Test)",
                numerical_value=13.5,
                original_value_text="13.5",
                unit="g/dL",
                reference_min=12.0,
                reference_max=16.5,
                measured_at=datetime(2026, 1, 15, tzinfo=timezone.utc),
                extraction_confidence=0.96,
                patient_confirmed=True,
            )
            db.add(measurement)
            db.commit()
        finally:
            db.close()

        rep_res = client.get("/api/patient/reports", headers=headers)
        assert rep_res.status_code == 200
        reports = rep_res.json()
        assert len(reports) == 1
        assert reports[0]["original_filename"] == "synthetic_test_cbc.pdf"

        meas_res = client.get("/api/patient/measurements", headers=headers)
        assert meas_res.status_code == 200
        measurements = meas_res.json()
        assert len(measurements) == 1
        assert measurements[0]["test_name"] == "Hemoglobin (Synthetic Test)"
        assert measurements[0]["numerical_value"] == 13.5

        hist_res = client.get("/api/patient/health-history", headers=headers)
        assert hist_res.status_code == 200
        history = hist_res.json()
        assert history["reports_count"] == 1
        assert history["measurements_count"] == 1
        assert len(history["series"]) == 1


def test_7_foreign_key_constraints_and_safe_deletion(isolated_migrated_db):
    """Test 7: Invalid foreign keys fail and RESTRICT prevents unsafe deletion of parent records."""
    db = next(get_db())
    try:
        # Attempting to insert a Report with a non-existent patient_id raises IntegrityError
        bad_report = Report(
            patient_id=uuid.uuid4(),
            original_filename="orphan.pdf",
            storage_key=f"private/test/{uuid.uuid4()}.enc",
            file_checksum="c" * 64,
            mime_type="application/pdf",
            file_size=512,
        )
        db.add(bad_report)
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()

        # Deleting a PatientProfile that still owns a Report raises IntegrityError (RESTRICT)
        user = User(email="synthetic.fk@test.local", password_hash="hashed_test_pw")
        db.add(user)
        db.commit()
        db.refresh(user)

        profile = PatientProfile(user_id=user.id, date_of_birth=date(1990, 1, 1))
        db.add(profile)
        db.commit()
        db.refresh(profile)

        report = Report(
            patient_id=profile.id,
            original_filename="protected_record.pdf",
            storage_key=f"private/test/{uuid.uuid4()}.enc",
            file_checksum="d" * 64,
            mime_type="application/pdf",
            file_size=1024,
        )
        db.add(report)
        db.commit()

        db.delete(profile)
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()
    finally:
        db.close()


def test_8_patient_a_cannot_access_patient_b_records(isolated_migrated_db):
    """Test 8: Patient A and Patient B are strictly isolated; unauthenticated requests are rejected."""
    with TestClient(app) as client:
        # Unauthenticated access rejected
        assert client.get("/api/patient/profile").status_code == 401
        assert client.get("/api/patient/reports").status_code == 401
        assert client.get("/api/patient/measurements").status_code == 401
        assert client.get("/api/patient/health-history").status_code == 401

        token_a, _, profile_a = _register_and_create_profile(
            client, email="synthetic.a@test.local", dob="1991-01-01", gender="female"
        )
        token_b, _, profile_b = _register_and_create_profile(
            client, email="synthetic.b@test.local", dob="1993-02-02", gender="male"
        )

        # Insert a report & measurement strictly under Patient A
        db = next(get_db())
        try:
            rep_a = Report(
                patient_id=uuid.UUID(profile_a["id"]),
                original_filename="synthetic_patient_a_only.pdf",
                storage_key=f"private/test/{uuid.uuid4()}.enc",
                file_checksum="e" * 64,
                mime_type="application/pdf",
                file_size=4096,
            )
            db.add(rep_a)
            db.commit()
            db.refresh(rep_a)

            meas_a = Measurement(
                patient_id=uuid.UUID(profile_a["id"]),
                report_id=rep_a.id,
                test_name="Fasting Glucose (Synthetic A)",
                numerical_value=95.0,
                original_value_text="95",
                unit="mg/dL",
            )
            db.add(meas_a)
            db.commit()
        finally:
            db.close()

        headers_b = {"Authorization": f"Bearer {token_b}"}
        # Even if Patient B passes Patient A's patient_id in query params, server ignores it and uses JWT
        reports_b = client.get(
            f"/api/patient/reports?patient_id={profile_a['id']}", headers=headers_b
        )
        assert reports_b.status_code == 200
        assert reports_b.json() == []

        measurements_b = client.get(
            f"/api/patient/measurements?patient_id={profile_a['id']}", headers=headers_b
        )
        assert measurements_b.status_code == 200
        assert measurements_b.json() == []

        history_b = client.get("/api/patient/health-history", headers=headers_b)
        assert history_b.status_code == 200
        assert history_b.json()["patient_id"] == profile_b["id"]
        assert history_b.json()["reports_count"] == 0
        assert history_b.json()["measurements_count"] == 0


def test_10_audit_event_creation_without_sensitive_content(isolated_migrated_db):
    """Test 10: Security and access actions write non-sensitive AuditLog entries."""
    with TestClient(app) as client:
        token, user_data, _ = _register_and_create_profile(
            client, email="synthetic.audit@test.local", dob="1988-06-15", gender="other"
        )
        headers = {"Authorization": f"Bearer {token}"}
        client.get("/api/patient/reports", headers=headers)
        client.get("/api/patient/health-history", headers=headers)

        # Failed login attempt should also log outcome='denied'
        bad_login = client.post(
            "/api/auth/login",
            json={"email": "synthetic.audit@test.local", "password": "WrongPassword!"},
        )
        assert bad_login.status_code == 401

        db = next(get_db())
        try:
            logs = db.execute(
                select(AuditLog).where(AuditLog.actor_user_id == uuid.UUID(user_data["id"]))
            ).scalars().all()
            actions = {log.action for log in logs}
            assert "patient_registered" in actions
            assert "patient_profile_updated" in actions
            assert "patient_reports_listed" in actions
            assert "patient_health_history_viewed" in actions
            assert "user_login_failed" in actions
            assert any(log.outcome == "denied" for log in logs)
        finally:
            db.close()
