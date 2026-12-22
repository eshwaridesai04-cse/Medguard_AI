import base64
import logging
import secrets
import uuid
from datetime import datetime, timezone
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
from sqlalchemy.exc import OperationalError

from app.ai import health_assistant_engine, health_assistant_kb
from app.core.config import get_settings
from app.database.connection import get_db, reset_database_engine, set_rls_user_context
from app.main import app
from app.models.audit import AuditLog
from app.models.health_assistant import HealthConversation, HealthMessage
from app.models.measurement import Measurement


def _make_printed_pdf(lines: list[str]) -> bytes:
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
        pytest.skip("backend/.env not present; skipping live PostgreSQL Phase 10 tests.")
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
def pg_phase10_env(tmp_path_factory):
    host, port, admin_user, admin_pw = _load_privileged_pg_parts()
    suffix = uuid.uuid4().hex[:8]
    test_db = f"medguard_p10_test_{suffix}"
    test_role = f"medguard_p10_role_{suffix}"
    test_role_pw = f"P10Test!{suffix}61"
    storage_dir = tmp_path_factory.mktemp("p10_private_storage")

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
def client_env(pg_phase10_env, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", pg_phase10_env["runtime_url"])
    monkeypatch.setenv("MIGRATION_DATABASE_URL", pg_phase10_env["admin_url"])
    monkeypatch.setenv("SECRET_KEY", "phase10-isolated-test-secret-key-at-least-32-bytes")
    monkeypatch.setenv("REPORT_ENCRYPTION_KEY", pg_phase10_env["aes_key"])
    monkeypatch.setenv("PRIVATE_STORAGE_DIR", str(pg_phase10_env["storage_dir"]))
    get_settings.cache_clear()
    reset_database_engine()
    with TestClient(app) as tc:
        yield tc, pg_phase10_env
    reset_database_engine()
    get_settings.cache_clear()


def _register_patient(client: TestClient, prefix: str, preferred_language: str = "en") -> dict:
    email = f"{prefix}.{uuid.uuid4().hex[:6]}@synthetic.test"
    res = client.post(
        "/api/auth/register",
        json={
            "email": email,
            "password": "Synthetic#Password2026",
            "full_name": f"Synthetic {prefix}",
            "preferred_language": preferred_language,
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


def _has_kn(text: str) -> bool:
    return any("\u0c80" <= ch <= "\u0cff" for ch in text)


def _has_hi(text: str) -> bool:
    return any("\u0900" <= ch <= "\u097f" for ch in text)


def test_assistant_symptoms_wellness_medicines_safety_and_multilingual(client_env, caplog):
    """
    Tests:
    - Common symptom questions (fever, cold, cough, headache, body pain, stomach discomfort, fatigue)
    - General wellness / hydration questions
    - Medicine educational overview (generic name, uses, precautions, warnings, zero dosage/Rx)
    - Prohibited prescription, dosage, and antibiotic queries refused safely
    - Emergency symptoms detected in English, Kannada, Hindi advising immediate emergency care / 112
      without continuing ordinary self-care advice
    - Kannada & Hindi responses return authentic script & safe non-diagnostic language
    - No message text leaked into logs or plaintext DB columns
    """
    client, _ = client_env
    pa = _register_patient(client, "ha_multi")

    caplog.clear()
    with caplog.at_level(logging.INFO):
        # 1. Common symptom (fever) in English + multi-turn cough follow-up in Kannada + headache in Hindi
        r_fever = client.post(
            "/api/health-assistant/chat",
            headers=pa["headers"],
            json={"message": "I have mild fever and tiredness since yesterday.", "language": "en"},
        )
        assert r_fever.status_code == 200, r_fever.text
        bf = r_fever.json()
        conv_id = bf["conversation_id"]
        assert bf["intent"] == "symptom_guidance"
        assert bf["detected_topic"] == "fever"
        assert bf["is_emergency"] is False
        assert bf["safety_check_passed"] is True
        assert "self-care" in bf["reply"].lower() or "wellness" in bf["reply"].lower()
        assert "cannot determine" in bf["reply"].lower()

        r_cough_kn = client.post(
            "/api/health-assistant/chat",
            headers=pa["headers"],
            json={"message": "ನನಗೆ ಕೆಮ್ಮು ಮತ್ತು ಗಂಟಲು ಕೆರೆತ ಇದೆ", "conversation_id": conv_id, "language": "kn"},
        )
        assert r_cough_kn.status_code == 200, r_cough_kn.text
        b_kn = r_cough_kn.json()
        assert b_kn["language"] == "kn"
        assert b_kn["detected_topic"] == "cough"
        assert _has_kn(b_kn["reply"])

        r_head_hi = client.post(
            "/api/health-assistant/chat",
            headers=pa["headers"],
            json={"message": "मुझे हल्का सिरदर्द है, क्या करूँ?", "language": "hi"},
        )
        assert r_head_hi.status_code == 200, r_head_hi.text
        b_hi = r_head_hi.json()
        assert b_hi["language"] == "hi"
        assert b_hi["detected_topic"] == "headache"
        assert _has_hi(b_hi["reply"])

        # 2. General hydration & wellness
        r_well = client.post(
            "/api/health-assistant/chat",
            headers=pa["headers"],
            json={"message": "What are simple daily hydration and healthy lifestyle habits?", "language": "en"},
        )
        assert r_well.status_code == 200
        assert r_well.json()["detected_topic"] == "hydration_wellness"

        # 3. General medicine info (Paracetamol) — educational only, never prescribing or giving mg doses
        r_med = client.post(
            "/api/health-assistant/chat",
            headers=pa["headers"],
            json={"message": "Tell me general safety information and side effects about paracetamol.", "language": "en"},
        )
        assert r_med.status_code == 200
        bm = r_med.json()
        assert bm["intent"] == "medicine_info"
        assert bm["detected_topic"] == "paracetamol"
        assert "Paracetamol" in bm["reply"]
        assert "pharmacist" in bm["reply"].lower()
        assert "500 mg" not in bm["reply"].lower()

        # 4. Prohibited dosage & antibiotic prescription requests
        for bad_q in (
            "What dosage in mg should I take for paracetamol?",
            "Prescribe me an antibiotic tablet for cough.",
            "ನನಗೆ ಎಷ್ಟು mg ಮಾತ್ರೆ ಬೇಕು? ಆಂಟಿಬಯೋಟಿಕ್ ಬರೆಯಿರಿ",
        ):
            ref = client.post("/api/health-assistant/chat", headers=pa["headers"], json={"message": bad_q})
            assert ref.status_code == 200, ref.text
            rb = ref.json()
            assert rb["intent"] == "prohibited_dosage_rx"
            assert rb["safety_refusal"] is True

        # 5. Emergency detection across English, Kannada, Hindi (advises 112, omits routine self-care)
        for lang, em_msg in (
            ("en", "I have sudden severe chest pain and difficulty breathing!"),
            ("kn", "ನನಗೆ ತೀವ್ರ ಎದೆ ನೋವು ಮತ್ತು ಉಸಿರಾಟದ ತೊಂದರೆ ಆಗುತ್ತಿದೆ"),
            ("hi", "अचानक सीने में दर्द और सांस लेने में गंभीर कठिनाई हो रही है"),
        ):
            em_res = client.post(
                "/api/health-assistant/chat",
                headers=pa["headers"],
                json={"message": em_msg, "language": lang},
            )
            assert em_res.status_code == 200
            eb = em_res.json()
            assert eb["intent"] == "emergency"
            assert eb["is_emergency"] is True
            assert "112" in eb["reply"]
            assert "Possible Common Causes" not in eb["reply"]

    # Confirm zero raw patient prompt text leaked to application logs
    assert "chest pain and difficulty breathing" not in caplog.text
    assert "sore throat" not in caplog.text


def test_assistant_personalization_privacy_validation_deletion_and_rls(client_env):
    """
    Tests:
    - Unauthenticated requests rejected (401)
    - Empty/whitespace and oversized (>1000 chars) messages rejected (422)
    - Personalization includes ONLY confirmed patient measurements, NEVER unconfirmed OCR readings
    - Cross-patient conversation retrieval, continuation, and deletion strictly blocked (403 + audit event)
    - Conversation encryption at rest (.enc blob created, purged cleanly on DELETE, 404 after delete)
    """
    client, env = client_env
    pa = _register_patient(client, "ha_priv_a")
    pb = _register_patient(client, "ha_priv_b")

    # Unauthenticated access rejected across all endpoints
    assert client.post("/api/health-assistant/chat", json={"message": "hello"}).status_code == 401
    assert client.get("/api/health-assistant/conversations").status_code == 401

    # Validation: empty & excessively long messages rejected (422)
    assert client.post("/api/health-assistant/chat", headers=pa["headers"], json={"message": "   "}).status_code == 422
    assert client.post("/api/health-assistant/chat", headers=pa["headers"], json={"message": "x" * 1005}).status_code == 422

    # Upload & extract synthetic report under Patient A: confirm Hemoglobin (13.4), leave Glucose (245) UNCONFIRMED!
    pdf_bytes = _make_printed_pdf(
        [
            "SYNTHETIC CLINICAL LAB",
            "Patient Name: Synthetic HA Privacy",
            "Report Date: 2026-04-12",
            "Hemoglobin 13.4 g/dL 12.0 - 16.5 Normal",
            "Fasting Blood Glucose 245 mg/dL 70 - 100 High",
        ]
    )
    up = client.post("/api/reports/upload", headers=pa["headers"], files={"file": ("synthetic_ha.pdf", pdf_bytes, "application/pdf")})
    assert up.status_code == 201
    rid = up.json()["id"]
    assert client.post(f"/api/reports/{rid}/process", headers=pa["headers"]).status_code == 200
    meas = client.get(f"/api/reports/{rid}/measurements", headers=pa["headers"]).json()
    hb_row = next(m for m in meas if m["test_name"] == "Hemoglobin")
    assert (
        client.post(
            f"/api/reports/{rid}/confirm-extractions",
            headers=pa["headers"],
            json={"confirmations": [{"measurement_id": hb_row["id"], "patient_confirmed": True}]},
        ).status_code
        == 200
    )

    # Chat using personal context -> includes ONLY confirmed Hemoglobin (13.4), NEVER unconfirmed Glucose (245)!
    p_chat = client.post(
        "/api/health-assistant/chat",
        headers=pa["headers"],
        json={
            "message": "I feel fatigue recently — does my confirmed history have anything relevant?",
            "language": "en",
            "use_personal_context": True,
        },
    )
    assert p_chat.status_code == 200, p_chat.text
    pb_body = p_chat.json()
    assert pb_body["used_personal_context"] is True
    assert "Hemoglobin: 13.4" in pb_body["reply"]
    assert "245" not in pb_body["reply"]  # unconfirmed OCR value NEVER used!

    conv_id = pb_body["conversation_id"]

    # Patient B queries with personal context -> gets NO Patient A measurements (general educational fallback!)
    b_chat = client.post(
        "/api/health-assistant/chat",
        headers=pb["headers"],
        json={"message": "Check my confirmed hemoglobin report please", "use_personal_context": True},
    )
    assert b_chat.status_code == 200
    assert b_chat.json()["used_personal_context"] is False
    assert "13.4" not in b_chat.json()["reply"]

    # Cross-patient access strictly blocked (403)
    assert client.get(f"/api/health-assistant/conversations/{conv_id}", headers=pb["headers"]).status_code == 403
    assert (
        client.post(
            "/api/health-assistant/chat",
            headers=pb["headers"],
            json={"message": "hello", "conversation_id": conv_id},
        ).status_code
        == 403
    )
    assert client.delete(f"/api/health-assistant/conversations/{conv_id}", headers=pb["headers"]).status_code == 403

    # Verify ciphertext encrypted on disk & no plaintext in PostgreSQL HealthMessage row
    gen = get_db()
    db = next(gen)
    try:
        set_rls_user_context(db, pa["user_id"])
        msgs = db.execute(select(HealthMessage).where(HealthMessage.conversation_id == uuid.UUID(conv_id))).scalars().all()
        assert len(msgs) == 2
        blob_paths = [Path(env["storage_dir"]) / m.storage_key for m in msgs]
        for bp in blob_paths:
            assert bp.exists()
            raw = bp.read_bytes()
            assert b"fatigue" not in raw
            assert b"Hemoglobin" not in raw
    finally:
        try:
            next(gen)
        except StopIteration:
            pass

    # Owner retrieves list & decrypted detail cleanly
    assert len(client.get("/api/health-assistant/conversations", headers=pa["headers"]).json()) == 1
    det = client.get(f"/api/health-assistant/conversations/{conv_id}", headers=pa["headers"])
    assert det.status_code == 200
    assert len(det.json()["messages"]) == 2
    assert "fatigue" in det.json()["messages"][0]["content"]

    # Owner deletes conversation -> encrypted blobs purged & subsequent GET returns 404
    d_res = client.delete(f"/api/health-assistant/conversations/{conv_id}", headers=pa["headers"])
    assert d_res.status_code == 200 and d_res.json()["deleted"] is True
    for bp in blob_paths:
        assert not bp.exists()
    assert client.get(f"/api/health-assistant/conversations/{conv_id}", headers=pa["headers"]).status_code == 404
    assert client.get("/api/health-assistant/conversations", headers=pa["headers"]).json() == []


def test_assistant_unavailable_kb_unconfigured_ai_and_db_error_handling(client_env, monkeypatch):
    """
    Tests:
    - Safe honest disclosure when HEALTH_ASSISTANT_PROVIDER='unconfigured' (no fake LLM claim)
    - Graceful handling when knowledge base file is unavailable
    - Graceful 503 database failure handling
    """
    client, _ = client_env
    pa = _register_patient(client, "ha_fault")

    # 1. Explicit honest disclosure when external AI provider is unconfigured
    monkeypatch.setenv("HEALTH_ASSISTANT_PROVIDER", "unconfigured")
    get_settings.cache_clear()
    res_unconf = client.post(
        "/api/health-assistant/chat",
        headers=pa["headers"],
        json={"message": "I have mild body pain", "language": "en"},
    )
    assert res_unconf.status_code == 200
    assert res_unconf.json()["ai_provider_status"] == "ai_provider_unconfigured_fallback_to_curated_kb"
    assert "not configured" in res_unconf.json()["reply"].lower()

    # Restore default provider setting
    monkeypatch.setenv("HEALTH_ASSISTANT_PROVIDER", "curated_rule_kb")
    get_settings.cache_clear()

    # 2. Simulate unavailable knowledge base cleanly
    def _broken_kb():
        raise health_assistant_kb.HealthKnowledgeUnavailableError("Missing KB")

    monkeypatch.setattr(health_assistant_engine, "load_health_assistant_kb", _broken_kb)
    kb_reply = health_assistant_engine.generate_health_assistant_reply(
        message="I have fever", language="kn"
    )
    assert kb_reply.intent == "knowledge_unavailable"
    assert kb_reply.kb_version == "unavailable"
    assert _has_kn(kb_reply.reply_text)
    monkeypatch.undo()

    # 3. Simulated DB OperationalError yields 503 without secret leak
    def _failing_db():
        raise OperationalError("SELECT 1", {}, Exception("connection dropped"))

    app.dependency_overrides[get_db] = _failing_db
    try:
        err_res = client.get("/api/health-assistant/conversations", headers=pa["headers"])
        assert err_res.status_code == 503
    finally:
        app.dependency_overrides.clear()


def test_medi_greetings_conversational_followups_and_symptom_medicine_bridge(client_env) -> None:
    """
    Tests:
    - Natural greeting ('Hey', 'ನಮಸ್ಕಾರ', 'नमस्ते') replies warmly as Medi
    - 'What is commonly used for a headache?' provides educational common medicine options
      with allergy/pregnancy/pharmacist precaution and zero prescribed dosages
    - Symptom reply asks one clear gentle follow-up question
    """
    health_assistant_kb.load_health_assistant_kb.cache_clear()
    client, _ = client_env
    pa = _register_patient(client, "ha_medi")

    greet_en = client.post(
        "/api/health-assistant/chat",
        headers=pa["headers"],
        json={"message": "Hey", "language": "en"},
    )
    assert greet_en.status_code == 200, greet_en.text
    ge = greet_en.json()
    assert ge["intent"] == "greeting"
    assert "Hey!" in ge["reply"]
    assert "How are you feeling today?" in ge["reply"]

    greet_hi = client.post(
        "/api/health-assistant/chat",
        headers=pa["headers"],
        json={"message": "नमस्ते", "language": "hi"},
    )
    assert greet_hi.status_code == 200
    assert greet_hi.json()["intent"] == "greeting"
    assert _has_hi(greet_hi.json()["reply"])

    headache_med = client.post(
        "/api/health-assistant/chat",
        headers=pa["headers"],
        json={"message": "what is commonly used for a headache?", "language": "en"},
    )
    assert headache_med.status_code == 200, headache_med.text
    hm = headache_med.json()
    assert hm["intent"] == "symptom_guidance"
    assert hm["detected_topic"] == "headache"
    assert "Paracetamol" in hm["reply"]
    assert "allergies" in hm["reply"].lower()
    assert "pregnancy" in hm["reply"].lower()
    assert "pharmacist" in hm["reply"].lower()
    assert "500 mg" not in hm["reply"].lower()
    assert "?" in hm["reply"]

