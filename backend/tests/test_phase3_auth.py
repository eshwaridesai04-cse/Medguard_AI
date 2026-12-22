import uuid
from datetime import timedelta
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.core.config import get_settings
from app.core.security import issue_auth_session_token
from app.database.connection import get_db, get_engine, reset_database_engine
from app.main import app
from app.models.audit import AuditLog
from app.models.user import User


@pytest.fixture()
def auth_test_db(tmp_path: Path, monkeypatch):
    """
    Isolated temporary test database with Alembic migrations applied.
    Never touches production data.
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

    test_db_url = f"sqlite:///{(tmp_path / 'test_phase3_auth.db').as_posix()}"
    monkeypatch.setenv("DATABASE_URL", test_db_url)
    monkeypatch.setenv("SECRET_KEY", "phase3-isolated-test-secret-key-minimum-32-bytes")
    monkeypatch.setenv("MAX_FAILED_LOGIN_ATTEMPTS", "3")
    get_settings.cache_clear()
    reset_database_engine()

    engine = get_engine()
    assert engine is not None

    alembic_cfg = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    alembic_cfg.set_main_option("sqlalchemy.url", test_db_url)
    command.upgrade(alembic_cfg, "head")

    yield engine

    get_settings.cache_clear()
    reset_database_engine()


def test_1_and_3_successful_registration_and_argon2id_hashing(auth_test_db):
    """Test 1 & 3: Valid registration creates UUID User + PatientProfile with Argon2id hash."""
    raw_password = "StrongPatient#2026"
    with TestClient(app) as client:
        res = client.post(
            "/api/auth/register",
            json={
                "email": "Synthetic.Patient1@Test.Local",
                "password": raw_password,
                "full_name": "Ananya   Rao",
                "date_of_birth": "1996-05-10",
                "preferred_language": "Kannada",
            },
        )
        assert res.status_code == 201, res.text
        data = res.json()
        assert data["token_type"] == "bearer"
        assert data["access_token"]
        assert uuid.UUID(data["user"]["id"])
        assert data["user"]["email"] == "synthetic.patient1@test.local"
        assert data["user"]["role"] == "patient"
        assert "password_hash" not in data["user"]
        assert "password" not in res.text.lower() or "password_hash" not in res.text
        assert data["profile"]["full_name"] == "Ananya Rao"
        assert data["profile"]["preferred_language"] == "kn"

        # Verify password_hash in DB uses Argon2id and never plaintext
        db = next(get_db())
        try:
            user = db.execute(
                select(User).where(User.email == "synthetic.patient1@test.local")
            ).scalar_one()
            assert user.password_hash.startswith("$argon2id$")
            assert raw_password not in user.password_hash
        finally:
            db.close()

        # Weak password rejected by policy
        weak = client.post(
            "/api/auth/register",
            json={
                "email": "weak@test.local",
                "password": "password123",
                "full_name": "Weak Test",
                "preferred_language": "en",
            },
        )
        assert weak.status_code == 422


def test_2_duplicate_email_registration(auth_test_db):
    """Test 2: Registering the same email twice returns 409 Conflict."""
    payload = {
        "email": "dup.patient@test.local",
        "password": "StrongPassword!1",
        "full_name": "Duplicate Test",
        "preferred_language": "en",
    }
    with TestClient(app) as client:
        first = client.post("/api/auth/register", json=payload)
        assert first.status_code == 201

        second = client.post(
            "/api/auth/register",
            json={**payload, "email": "DUP.PATIENT@test.local"},
        )
        assert second.status_code == 409


def test_4_and_5_login_success_incorrect_password_and_throttling(auth_test_db):
    """Test 4 & 5: Login succeeds with valid password, fails generically on bad password, and throttles."""
    with TestClient(app) as client:
        client.post(
            "/api/auth/register",
            json={
                "email": "login.patient@test.local",
                "password": "ValidPassword#99",
                "full_name": "Login Tester",
                "preferred_language": "hi",
            },
        )

        ok = client.post(
            "/api/auth/login",
            json={"email": "login.patient@test.local", "password": "ValidPassword#99"},
        )
        assert ok.status_code == 200
        assert ok.json()["access_token"]
        assert ok.json()["profile"]["preferred_language"] == "hi"

        # Incorrect password vs unknown email return identical generic error message
        bad_pw = client.post(
            "/api/auth/login",
            json={"email": "login.patient@test.local", "password": "WrongPassword!1"},
        )
        unknown = client.post(
            "/api/auth/login",
            json={"email": "nobody.exists@test.local", "password": "WrongPassword!1"},
        )
        assert bad_pw.status_code == 401
        assert unknown.status_code == 401
        assert bad_pw.json()["detail"] == unknown.json()["detail"] == "Invalid email or password."

        # Exceed MAX_FAILED_LOGIN_ATTEMPTS=3 -> 429 lockout
        client.post(
            "/api/auth/login",
            json={"email": "login.patient@test.local", "password": "WrongPassword!2"},
        )
        client.post(
            "/api/auth/login",
            json={"email": "login.patient@test.local", "password": "WrongPassword!3"},
        )
        locked = client.post(
            "/api/auth/login",
            json={"email": "login.patient@test.local", "password": "ValidPassword#99"},
        )
        assert locked.status_code == 429


def test_6_and_7_invalid_and_expired_jwt_rejected(auth_test_db):
    """Test 6 & 7: Malformed/tampered JWT and expired JWT are rejected with 401."""
    with TestClient(app) as client:
        reg = client.post(
            "/api/auth/register",
            json={
                "email": "jwt.patient@test.local",
                "password": "JwtPassword#2026",
                "full_name": "JWT Tester",
                "preferred_language": "en",
            },
        )
        assert reg.status_code == 201
        user_id = uuid.UUID(reg.json()["user"]["id"])
        valid_token = reg.json()["access_token"]

        # Tampered token
        tampered = valid_token[:-4] + "XXXX"
        assert client.get("/api/auth/me", headers={"Authorization": f"Bearer {tampered}"}).status_code == 401
        assert client.get("/api/auth/me", headers={"Authorization": "Bearer not.a.jwt"}).status_code == 401
        assert client.get("/api/auth/me").status_code == 401

        # Expired token issued for an existing user
        db = next(get_db())
        try:
            user = db.execute(select(User).where(User.id == user_id)).scalar_one()
            expired_token = issue_auth_session_token(
                db, user, expires_delta=timedelta(seconds=-30)
            )
        finally:
            db.close()

        exp_res = client.get("/api/auth/me", headers={"Authorization": f"Bearer {expired_token}"})
        assert exp_res.status_code == 401


def test_8_and_9_own_profile_access_update_and_idor_protection(auth_test_db):
    """Test 8 & 9: Patient accesses/updates own profile; cannot access/modify another patient's profile."""
    with TestClient(app) as client:
        reg_a = client.post(
            "/api/auth/register",
            json={
                "email": "patient.alpha@test.local",
                "password": "AlphaPassword!1",
                "full_name": "Patient Alpha",
                "preferred_language": "en",
            },
        )
        reg_b = client.post(
            "/api/auth/register",
            json={
                "email": "patient.beta@test.local",
                "password": "BetaPassword!1",
                "full_name": "Patient Beta",
                "preferred_language": "kn",
            },
        )
        token_a = reg_a.json()["access_token"]
        profile_a_id = reg_a.json()["profile"]["id"]
        token_b = reg_b.json()["access_token"]
        user_b_id = reg_b.json()["user"]["id"]
        profile_b_id = reg_b.json()["profile"]["id"]

        # Own profile read & update
        me_a = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token_a}"})
        assert me_a.status_code == 200
        assert me_a.json()["profile"]["full_name"] == "Patient Alpha"

        upd_a = client.put(
            "/api/auth/me",
            headers={"Authorization": f"Bearer {token_a}"},
            json={"full_name": "Patient Alpha Updated", "gender": "female", "preferred_language": "Hindi"},
        )
        assert upd_a.status_code == 200
        assert upd_a.json()["profile"]["full_name"] == "Patient Alpha Updated"
        assert upd_a.json()["profile"]["preferred_language"] == "hi"
        assert upd_a.json()["profile"]["gender"] == "female"

        # IDOR attempt 1: Trying to inject another user's user_id or profile_id into PUT /api/auth/me is rejected
        idor_put = client.put(
            "/api/auth/me",
            headers={"Authorization": f"Bearer {token_a}"},
            json={"user_id": user_b_id, "full_name": "Hacked"},
        )
        assert idor_put.status_code == 422

        # IDOR attempt 2: Passing ?patient_id=<other> on GET /api/auth/me or /api/patient/profile never leaks Patient B
        me_b_spoof = client.get(
            f"/api/auth/me?patient_id={profile_a_id}&user_id={reg_a.json()['user']['id']}",
            headers={"Authorization": f"Bearer {token_b}"},
        )
        assert me_b_spoof.status_code == 200
        assert me_b_spoof.json()["profile"]["id"] == profile_b_id
        assert me_b_spoof.json()["profile"]["full_name"] == "Patient Beta"

        # Role-based restriction: non-patient role cannot access patient profile routes
        db = next(get_db())
        try:
            user_b = db.execute(select(User).where(User.id == uuid.UUID(user_b_id))).scalar_one()
            user_b.role = "clinician"
            db.commit()
        finally:
            db.close()

        rbac_res = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token_b}"})
        assert rbac_res.status_code == 403


def test_10_logout_and_revoked_token_rejection(auth_test_db):
    """Test 10: POST /api/auth/logout revokes the DB session and rejects any reuse of that JWT."""
    with TestClient(app) as client:
        reg = client.post(
            "/api/auth/register",
            json={
                "email": "logout.patient@test.local",
                "password": "LogoutPassword#1",
                "full_name": "Logout Tester",
                "preferred_language": "en",
            },
        )
        assert reg.status_code == 201
        token = reg.json()["access_token"]
        user_id = uuid.UUID(reg.json()["user"]["id"])
        headers = {"Authorization": f"Bearer {token}"}

        assert client.get("/api/auth/me", headers=headers).status_code == 200

        logout_res = client.post("/api/auth/logout", headers=headers)
        assert logout_res.status_code == 200
        assert logout_res.json()["logged_out"] is True

        # Reusing the revoked JWT must fail on every protected endpoint
        assert client.get("/api/auth/me", headers=headers).status_code == 401
        assert (
            client.put("/api/auth/me", headers=headers, json={"full_name": "After Logout"}).status_code
            == 401
        )
        assert client.post("/api/auth/logout", headers=headers).status_code == 401

        # Verify audit log recorded logout without storing token
        db = next(get_db())
        try:
            logs = db.execute(select(AuditLog).where(AuditLog.actor_user_id == user_id)).scalars().all()
            assert any(l.action == "user_logged_out" and l.outcome == "success" for l in logs)
        finally:
            db.close()


def test_11_invalid_email_rejected_cleanly(auth_test_db):
    """Test 11: Invalid email formats are rejected cleanly with HTTP 422 without DB errors."""
    with TestClient(app) as client:
        bad = client.post(
            "/api/auth/register",
            json={
                "email": "not-an-email",
                "password": "StrongPassword!1",
                "full_name": "Invalid Email User",
                "preferred_language": "en",
            },
        )
        assert bad.status_code == 422

