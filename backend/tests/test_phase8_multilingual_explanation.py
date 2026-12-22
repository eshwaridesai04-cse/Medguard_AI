import base64
import secrets
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Optional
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

from app.ai.explanation_engine import (
    ExplanationMeasurementInput,
    enforce_medical_safety_guard,
    generate_multilingual_report_explanation,
)
from app.ai.medical_knowledge_base import get_kb_parameter, get_knowledge_base_metadata
from app.core.config import get_settings
from app.database.connection import get_db, reset_database_engine, set_rls_user_context
from app.main import app
from app.models.explanation import ReportExplanation
from app.models.measurement import Measurement
from app.models.report import ReportExtraction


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
        pytest.skip("backend/.env not present; skipping live PostgreSQL Phase 8 tests.")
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
def pg_phase8_env(tmp_path_factory):
    host, port, admin_user, admin_pw = _load_privileged_pg_parts()
    suffix = uuid.uuid4().hex[:8]
    test_db = f"medguard_p8_test_{suffix}"
    test_role = f"medguard_p8_role_{suffix}"
    test_role_pw = f"P8Test!{suffix}42"
    storage_dir = tmp_path_factory.mktemp("p8_private_storage")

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
def client_env(pg_phase8_env, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", pg_phase8_env["runtime_url"])
    monkeypatch.setenv("MIGRATION_DATABASE_URL", pg_phase8_env["admin_url"])
    monkeypatch.setenv("SECRET_KEY", "phase8-isolated-test-secret-key-at-least-32-bytes")
    monkeypatch.setenv("REPORT_ENCRYPTION_KEY", pg_phase8_env["aes_key"])
    monkeypatch.setenv("PRIVATE_STORAGE_DIR", str(pg_phase8_env["storage_dir"]))
    get_settings.cache_clear()
    reset_database_engine()
    with TestClient(app) as tc:
        yield tc, pg_phase8_env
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


def _upload_process_confirm(
    client: TestClient,
    headers: dict[str, str],
    filename: str,
    lines: list[str],
    *,
    confirm_all: bool = True,
) -> tuple[uuid.UUID, list[dict]]:
    pdf_bytes = _make_printed_pdf([lines])
    up = client.post(
        "/api/reports/upload",
        headers=headers,
        files={"file": (filename, pdf_bytes, "application/pdf")},
    )
    assert up.status_code == 201, up.text
    report_id = uuid.UUID(up.json()["id"])

    proc = client.post(f"/api/reports/{report_id}/process", headers=headers)
    assert proc.status_code == 200, proc.text

    meas_res = client.get(f"/api/reports/{report_id}/measurements", headers=headers)
    assert meas_res.status_code == 200, meas_res.text
    measurements = meas_res.json()

    if confirm_all and measurements:
        conf_res = client.post(
            f"/api/reports/{report_id}/confirm-extractions",
            headers=headers,
            json={
                "confirmations": [
                    {
                        "measurement_id": m["id"],
                        "patient_confirmed": True,
                        "confirmation_notes": "Synthetic fixture confirmed",
                    }
                    for m in measurements
                ]
            },
        )
        assert conf_res.status_code == 200, conf_res.text
        measurements = conf_res.json()["measurements"]
    return report_id, measurements


def _contains_kannada_script(text: str) -> bool:
    return any("\u0c80" <= ch <= "\u0cff" for ch in text)


def _contains_devanagari_script(text: str) -> bool:
    return any("\u0900" <= ch <= "\u097f" for ch in text)


def test_1_2_3_4_5_6_7_multilingual_explanations_and_exact_preservation(client_env):
    """
    Tests 1, 2, 3, 4, 5, 6, 7:
    - Meaningful English (`en`), Kannada (`kn`), and Hindi (`hi`) explanations from actual DB records
    - Accurate curated medical terminology from versioned KB alongside English parameter names
    - Exact preservation of numeric values (`10.8`, `184`), units (`g/dL`, `mg/dL`), dates (`2026-04-12`), and lab ranges (`12.0 - 16.5`, `70.0 - 100.0`)
    - Historical comparison integrated cleanly when >= 2 confirmed reports exist
    - Non-duplicating provenance metadata saved in PostgreSQL `report_explanations`
    """
    client, _ = client_env
    pa = _register_patient(client, "multi_exp")

    # Report 1 (earlier) for longitudinal history context
    older_report_id, _ = _upload_process_confirm(
        client,
        pa["headers"],
        "synthetic_feb.pdf",
        [
            "SYNTHETIC CLINICAL DIAGNOSTICS",
            "Patient Name: Synthetic Multilingual",
            "Report Date: 2026-02-10",
            "Hemoglobin 13.2 g/dL 12.0 - 16.5 Normal",
            "Fasting Blood Glucose 96 mg/dL 70.0 - 100.0 Normal",
        ],
    )
    # Report 2 (current) with abnormal Hemoglobin & Glucose
    rid, meas = _upload_process_confirm(
        client,
        pa["headers"],
        "synthetic_apr.pdf",
        [
            "SYNTHETIC CLINICAL DIAGNOSTICS",
            "Patient Name: Synthetic Multilingual",
            "Report Date: 2026-04-12",
            "Hemoglobin 10.8 g/dL 12.0 - 16.5 Low",
            "Fasting Blood Glucose 184 mg/dL 70.0 - 100.0 High",
            "TSH 2.4 mIU/L 0.4 - 4.2 Normal",
        ],
    )
    assert len(meas) == 3

    # Verify knowledge base endpoints across all 3 languages
    kb_meta = get_knowledge_base_metadata()
    assert kb_meta.version == "kb-v1.0.0"
    assert len(kb_meta.sources) >= 2

    kb_list = client.get("/api/medical-knowledge/parameters", headers=pa["headers"], params={"language": "kn"})
    assert kb_list.status_code == 200, kb_list.text
    kb_names = {p["standard_name"] for p in kb_list.json()["parameters"]}
    assert {
        "Hemoglobin",
        "WBC",
        "RBC",
        "Platelets",
        "Fasting Blood Glucose",
        "Serum Creatinine",
        "Total Cholesterol",
        "HDL Cholesterol",
        "LDL Cholesterol",
        "Vitamin D",
        "TSH",
    }.issubset(kb_names)

    kb_alias = client.get("/api/medical-knowledge/parameters/blood%20glucose", headers=pa["headers"], params={"language": "hi"})
    assert kb_alias.status_code == 200
    assert kb_alias.json()["standard_name"] == "Fasting Blood Glucose"
    assert _contains_devanagari_script(kb_alias.json()["what_it_measures"])

    # Generate & check English (`en`), Kannada (`kn`), and Hindi (`hi`)
    older_exp = client.get(
        f"/api/reports/{older_report_id}/explanation",
        headers=pa["headers"],
        params={"language": "en"},
    )
    assert older_exp.status_code == 200, older_exp.text
    older_body = older_exp.json()
    assert older_body["report_id"] == str(older_report_id)
    older_values = {
        row["test_name"]: row["value"]
        for row in older_body["full_explanation"]["section_3_lab_results"]
    }
    assert older_values["Hemoglobin"] == "13.2 g/dL"
    assert older_values["Fasting Blood Glucose"] == "96 mg/dL"

    exp_en = client.post(f"/api/reports/{rid}/explanation", headers=pa["headers"], json={"language": "en"})
    assert exp_en.status_code == 200, exp_en.text
    b_en = exp_en.json()

    exp_kn = client.get(f"/api/reports/{rid}/explanation", headers=pa["headers"], params={"language": "kn"})
    assert exp_kn.status_code == 200, exp_kn.text
    b_kn = exp_kn.json()

    exp_hi = client.get(f"/api/reports/{rid}/explanation", headers=pa["headers"], params={"language": "hi"})
    assert exp_hi.status_code == 200, exp_hi.text
    b_hi = exp_hi.json()
    assert b_en["report_id"] == str(rid)
    current_values = {
        row["test_name"]: row["value"]
        for row in b_en["full_explanation"]["section_3_lab_results"]
    }
    assert current_values["Hemoglobin"] == "10.8 g/dL"
    assert current_values["Fasting Blood Glucose"] == "184 mg/dL"
    assert current_values != older_values

    assert b_en["language"] == "en"
    assert b_kn["language"] == "kn"
    assert b_hi["language"] == "hi"
    assert b_en["safety_check_passed"] is True
    assert b_kn["translation_fallback_used"] is False
    assert b_hi["translation_fallback_used"] is False

    # Verify meaningful Kannada & Hindi scripts (NOT disguised English!)
    assert _contains_kannada_script(b_kn["overall_overview"])
    assert _contains_kannada_script(b_kn["doctor_consultation_guidance"])
    assert _contains_devanagari_script(b_hi["overall_overview"])
    assert _contains_devanagari_script(b_hi["doctor_consultation_guidance"])

    # Check structured summary completeness, exact value/unit/range/date preservation & longitudinal changes
    for body in (b_en, b_kn, b_hi):
        assert len(body["values_outside_reference_range"]) == 2
        assert len(body["historical_changes_summary"]) >= 2
        assert len(body["terminology_explanations"]) == 3
        assert body["explanation_record_id"] is not None

        by_name = {t["standard_name"]: t for t in body["terminology_explanations"]}
        hb = by_name["Hemoglobin"]
        assert hb["english_name"] == "Hemoglobin"
        assert "Hemoglobin" in hb["localized_name"]
        assert hb["recorded_value_text"] == "10.8"
        assert hb["recorded_unit"] == "g/dL"
        assert hb["printed_reference_range"] == "12.0 - 16.5"
        assert hb["test_date"] == "2026-04-12"
        assert hb["range_status"] == "below_reference_range"
        assert "10.8 g/dL" in hb["recorded_value_explanation"]
        assert "12.0 - 16.5" in hb["reference_range_explanation"]
        assert hb["historical_context"] is not None

        gluc = by_name["Fasting Blood Glucose"]
        assert gluc["recorded_value_text"] == "184"
        assert gluc["recorded_unit"] == "mg/dL"
        assert gluc["printed_reference_range"] == "70.0 - 100.0"
        assert gluc["range_status"] == "above_reference_range"

    # Verify unsupported language returns 422
    bad_lang = client.get(f"/api/reports/{rid}/explanation", headers=pa["headers"], params={"language": "fr"})
    assert bad_lang.status_code == 422

    # Verify DB provenance row stores metadata/IDs ONLY (no duplicated clinical prose)
    gen = get_db()
    db = next(gen)
    try:
        set_rls_user_context(db, pa["user_id"])
        meta_rows = db.execute(select(ReportExplanation).where(ReportExplanation.report_id == rid)).scalars().all()
        assert len(meta_rows) == 3  # en, kn, hi provenance records
        for mr in meta_rows:
            assert mr.knowledge_base_version == "kb-v1.0.0"
            assert len(mr.source_measurement_ids_json) == 3
    finally:
        try:
            next(gen)
        except StopIteration:
            pass


def test_8_9_10_13_low_confidence_ocr_missing_range_translation_fallback_and_medical_safety(client_env):
    """
    Tests 8, 9, 10, 13:
    - Low-confidence / unconfirmed OCR measurements are NOT interpreted as confirmed findings
    - Missing reference ranges never fabricate universal normal limits
    - Failed/unavailable dynamic translation triggers explicit fallback notice rather than silent English as Kannada/Hindi
    - Medical safety checks block diagnostic/prescription/false-normality assertions & emit urgent guidance on confirmed critical thresholds
    """
    client, _ = client_env
    pa = _register_patient(client, "safe_edge")

    pdf_bytes = _make_printed_pdf(
        [
            [
                "SYNTHETIC LAB SAFETY TEST",
                "Patient Name: Synthetic Edge Cases",
                "Report Date: 2026-04-14",
                "Hemoglobin 6.2 g/dL",
            ]
        ]
    )
    up = client.post("/api/reports/upload", headers=pa["headers"], files={"file": ("synthetic_crit.pdf", pdf_bytes, "application/pdf")})
    assert up.status_code == 201
    rid = uuid.UUID(up.json()["id"])
    assert client.post(f"/api/reports/{rid}/process", headers=pa["headers"]).status_code == 200

    # Inject a low-confidence unconfirmed measurement and confirm the critical Hemoglobin reading without ref range
    gen = get_db()
    db = next(gen)
    try:
        set_rls_user_context(db, pa["user_id"])
        existing_hb = db.execute(select(Measurement).where(Measurement.report_id == rid)).scalar_one()
        existing_hb.patient_confirmed = True
        existing_hb.needs_manual_confirmation = False
        existing_hb.reference_min = None
        existing_hb.reference_max = None
        existing_hb.reference_range_text = None

        db.add(
            Measurement(
                patient_id=pa["profile_id"],
                report_id=rid,
                test_name="Serum Creatinine",
                numerical_value=4.8,
                original_value_text="4.8",
                unit="mg/dL",
                reference_min=0.6,
                reference_max=1.3,
                reference_range_text="0.6 - 1.3",
                measured_at=datetime(2026, 4, 14, tzinfo=timezone.utc),
                page_number=1,
                extraction_confidence=48.0,
                needs_manual_confirmation=True,
                patient_confirmed=False,
            )
        )
        db.commit()
    finally:
        try:
            next(gen)
        except StopIteration:
            pass

    res = client.get(f"/api/reports/{rid}/explanation", headers=pa["headers"], params={"language": "kn"})
    assert res.status_code == 200, res.text
    body = res.json()
    by_name = {t["standard_name"]: t for t in body["terminology_explanations"]}

    # Missing reference range handled honestly without fabricating defaults
    hb = by_name["Hemoglobin"]
    assert hb["printed_reference_range"] is None
    assert hb["range_status"] == "reference_range_not_supplied"
    assert body["urgent_care_notice"] is not None  # 6.2 g/dL confirmed triggers calm urgent-care notice
    assert _contains_kannada_script(body["urgent_care_notice"])

    # Low-confidence unconfirmed Creatinine 4.8 NEVER interpreted as clinical abnormality or critical disease
    creat = by_name["Serum Creatinine"]
    assert creat["is_uncertain_ocr"] is True
    assert creat["range_status"] == "uncertain_pending_confirmation"
    assert "4.8" in creat["recorded_value_text"]
    assert not any("Serum Creatinine" in item for item in body["values_outside_reference_range"])

    # A newer failed retry must not hide this report's earlier successful extraction.
    retry_report_id, _ = _upload_process_confirm(
        client,
        pa["headers"],
        "synthetic_retry_report.pdf",
        [
            "SYNTHETIC CBC RETRY TEST",
            "Diagnosis: Follow-up of low hemoglobin",
            "Symptoms: fatigue",
            "Hemoglobin 10.2 g/dL 12.0 - 16.0",
        ],
    )
    gen = get_db()
    db = next(gen)
    try:
        set_rls_user_context(db, pa["user_id"])
        db.add(
            ReportExtraction(
                report_id=retry_report_id,
                extracted_text_storage_key=f"failed_test_{uuid.uuid4().hex}",
                extraction_status="failed",
                extraction_timestamp=datetime.now(timezone.utc) + timedelta(seconds=5),
                error_message="Synthetic retry failure",
            )
        )
        db.commit()
    finally:
        try:
            next(gen)
        except StopIteration:
            pass

    retry_exp = client.get(
        f"/api/reports/{retry_report_id}/explanation",
        headers=pa["headers"],
        params={"language": "en"},
    )
    assert retry_exp.status_code == 200, retry_exp.text
    retry_body = retry_exp.json()
    assert retry_body["report_id"] == str(retry_report_id)
    assert "Follow-up of low hemoglobin" in retry_body["full_explanation"]["section_1_summary"]
    assert "fatigue" in retry_body["full_explanation"]["section_2_symptoms_findings"]["summary"]
    assert retry_body["full_explanation"]["section_3_lab_results"][0]["value"] == "10.2 g/dL"

    # Test 10: Failing external translation provider on uncatalogued parameter emits explicit localized fallback
    class BrokenProvider:
        provider_name = "broken_mock"

        def translate(self, text: str, *, source_lang: str, target_lang: str) -> str:
            raise ConnectionError("Simulated translation API outage")

    uncat_exp = generate_multilingual_report_explanation(
        report_id=rid,
        patient_id=pa["profile_id"],
        report_filename="synthetic_custom.pdf",
        report_uploaded_at=datetime.now(timezone.utc),
        verification_status="NO_ISSUE_DETECTED_IN_AVAILABLE_CHECKS",
        measurements=[
            ExplanationMeasurementInput(
                measurement_id=uuid.uuid4(),
                test_name="Serum Ferritin Uncatalogued",
                numerical_value=42.0,
                original_value_text="42.0",
                unit="ng/mL",
                reference_min=15.0,
                reference_max=150.0,
                reference_range_text="15 - 150",
                measured_at=datetime.now(timezone.utc),
                extraction_confidence=95.0,
                needs_manual_confirmation=False,
                patient_confirmed=True,
            )
        ],
        longitudinal_by_param={},
        language="hi",
        allow_external_translation=True,
        translation_provider_override=BrokenProvider(),
    )
    assert uncat_exp.translation_fallback_used is True
    assert uncat_exp.translation_provider_used == "fallback_unavailable"
    assert "हिंदी अनुवाद सूचना" in uncat_exp.terminology_explanations[0].what_it_measures

    # Test 13: Medical safety guard rejects diagnostic / dosage / false-assurance phrases
    with pytest.raises(ValueError):
        enforce_medical_safety_guard(["You are diagnosed with diabetes and should take 500 mg tablet."])
    with pytest.raises(ValueError):
        enforce_medical_safety_guard(["You are completely healthy based on this report."])


def test_11_12_unauthorized_access_and_consent_based_explanation_access(client_env):
    """
    Tests 11 & 12:
    - Patient B without consent receives 403 on both POST and GET /explanation
    - Scoped `read_reports` consent grants Patient B read-only GET /explanation (in kn/hi/en)
    - Consented Patient B still receives 403 on mutating POST /explanation
    - Revoking consent immediately restores 403 on GET /explanation
    """
    client, _ = client_env
    pa = _register_patient(client, "exp_owner")
    pb = _register_patient(client, "exp_reader")

    rid, _ = _upload_process_confirm(
        client,
        pa["headers"],
        "synthetic_share.pdf",
        [
            "SYNTHETIC DIAGNOSTICS LAB",
            "Patient Name: Synthetic Shared Exp",
            "Report Date: 2026-04-12",
            "Hemoglobin 13.7 g/dL 12.0 - 16.5 Normal",
        ],
    )

    # Unauthorized Patient B blocked
    assert client.post(f"/api/reports/{rid}/explanation", headers=pb["headers"], json={"language": "en"}).status_code == 403
    assert client.get(f"/api/reports/{rid}/explanation", headers=pb["headers"], params={"language": "kn"}).status_code == 403

    # Owner generates & stores metadata, then grants scoped `read_reports` consent
    assert client.post(f"/api/reports/{rid}/explanation", headers=pa["headers"], json={"language": "kn"}).status_code == 200
    c_res = client.post(
        "/api/consents/",
        headers=pa["headers"],
        json={
            "authorized_user_email": pb["email"],
            "access_scope": "read_reports",
            "purpose": "Family multilingual explanation review",
            "target_report_id": str(rid),
            "expires_in_hours": 24,
        },
    )
    assert c_res.status_code == 201
    consent_id = c_res.json()["id"]

    # Consented family reader can retrieve Kannada explanation via GET, but cannot POST
    shared_kn = client.get(f"/api/reports/{rid}/explanation", headers=pb["headers"], params={"language": "kn"})
    assert shared_kn.status_code == 200, shared_kn.text
    assert _contains_kannada_script(shared_kn.json()["overall_overview"])
    assert client.post(f"/api/reports/{rid}/explanation", headers=pb["headers"], json={"language": "kn"}).status_code == 403

    # Revoke consent -> immediate 403
    assert client.post(f"/api/consents/{consent_id}/revoke", headers=pa["headers"]).status_code == 200
    assert client.get(f"/api/reports/{rid}/explanation", headers=pb["headers"], params={"language": "kn"}).status_code == 403
