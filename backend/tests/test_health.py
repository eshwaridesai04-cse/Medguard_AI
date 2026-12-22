from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import inspect

from app.core.config import get_settings
from app.database.connection import get_db, get_engine, reset_database_engine
from app.main import app, create_application


@pytest.fixture(autouse=True)
def isolated_env(monkeypatch):
    """Ensure tests never read or modify production database settings."""
    for var in (
        "DATABASE_URL",
        "POSTGRES_HOST",
        "POSTGRES_PORT",
        "POSTGRES_DB",
        "POSTGRES_USER",
        "POSTGRES_PASSWORD",
        "SECRET_KEY",
    ):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setattr(
        "app.core.config.Settings.model_config",
        {**get_settings().model_config, "env_file": None},
    )
    get_settings.cache_clear()
    reset_database_engine()
    yield
    get_settings.cache_clear()
    reset_database_engine()


def test_application_startup_without_database():
    """Application starts cleanly in development even when database env vars are unconfigured."""
    test_app = create_application()
    assert test_app.title == "MedGuard AI Backend"

    with TestClient(test_app) as client:
        res = client.get("/health")
        assert res.status_code == 200
        body = res.json()
        assert body["status"] == "degraded"
        assert body["database"]["configured"] is False
        assert body["database"]["connected"] is False
        assert body["database"]["status"] == "not_configured"


def test_root_endpoint():
    """GET / returns exact expected welcome payload."""
    with TestClient(app) as client:
        res = client.get("/")
        assert res.status_code == 200
        assert res.json() == {
            "message": "Welcome to MedGuard AI Backend",
            "status": "running",
        }


def test_health_and_db_diagnostics_when_database_connected(tmp_path: Path, monkeypatch):
    """
    When database is configured and reachable, Alembic migrations apply cleanly
    and GET /health and GET /api/db/health report connected state and all 11 tables.
    """
    test_db_url = f"sqlite:///{(tmp_path / 'test_medguard_health.db').as_posix()}"
    monkeypatch.setenv("DATABASE_URL", test_db_url)
    get_settings.cache_clear()
    reset_database_engine()

    alembic_cfg = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    alembic_cfg.set_main_option("sqlalchemy.url", test_db_url)
    command.upgrade(alembic_cfg, "head")

    engine = get_engine()
    assert engine is not None
    inspector = inspect(engine)
    tables = set(inspector.get_table_names())
    expected_tables = {
        "users",
        "patient_profiles",
        "auth_sessions",
        "login_attempts",
        "reports",
        "report_extractions",
        "report_explanations",
        "health_conversations",
        "health_messages",
        "measurements",
        "verification_results",
        "verification_evidence",
        "verification_rule_versions",
        "document_fingerprints",
        "model_registry",
        "model_evaluations",
        "consent_records",
        "family_access",
        "reminders",
        "audit_logs",
        "alembic_version",
    }
    assert expected_tables.issubset(tables)

    with TestClient(app) as client:
        res = client.get("/health")
        assert res.status_code == 200
        body = res.json()
        assert body["status"] == "healthy"
        assert body["database"]["connected"] is True

        diag_res = client.get("/api/db/health")
        assert diag_res.status_code == 200
        diag = diag_res.json()
        assert diag["connection_status"] == "connected"
        assert diag["migration_version"] == "0009_auto_followup_reminders"
        assert diag["table_count"] == 21


def test_database_unavailable_behavior(monkeypatch):
    """
    When database IS configured with an unreachable PostgreSQL target,
    GET /health and GET /api/db/health return 503 and never leak credentials.
    """
    secret_pw = "super_secret_do_not_leak_pw"
    monkeypatch.setenv("POSTGRES_HOST", "127.0.0.1")
    monkeypatch.setenv("POSTGRES_PORT", "59999")
    monkeypatch.setenv("POSTGRES_DB", "nonexistent_db")
    monkeypatch.setenv("POSTGRES_USER", "medguard_user")
    monkeypatch.setenv("POSTGRES_PASSWORD", secret_pw)
    get_settings.cache_clear()
    reset_database_engine()

    with TestClient(app) as client:
        res = client.get("/health")
        assert res.status_code == 503
        assert res.json()["status"] == "unhealthy"
        assert secret_pw not in res.text
        assert "medguard_user" not in res.text

        diag_res = client.get("/api/db/health")
        assert diag_res.status_code == 503
        diag = diag_res.json()
        assert diag["connection_status"] == "unavailable"
        assert secret_pw not in diag_res.text
        assert "medguard_user" not in diag_res.text


def test_get_db_dependency_raises_503_when_unconfigured():
    """Calling get_db() without database configuration fails safely with HTTP 503."""
    gen = get_db()
    with pytest.raises(Exception) as exc_info:
        next(gen)
    assert getattr(exc_info.value, "status_code", None) == 503
