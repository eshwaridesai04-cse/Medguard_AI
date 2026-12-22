import base64
import logging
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

from app.core.config import get_settings
from app.database.connection import get_db, reset_database_engine, set_rls_user_context
from app.main import app
from app.models.consent import ConsentRecord
from app.models.measurement import Measurement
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
        pytest.skip("backend/.env not present; skipping live PostgreSQL Phase 7 tests.")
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
def pg_phase7_env(tmp_path_factory):
    host, port, admin_user, admin_pw = _load_privileged_pg_parts()
    suffix = uuid.uuid4().hex[:8]
    test_db = f"medguard_p7_test_{suffix}"
    test_role = f"medguard_p7_role_{suffix}"
    test_role_pw = f"P7Test!{suffix}99"
    storage_dir = tmp_path_factory.mktemp("p7_private_storage")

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
def client_env(pg_phase7_env, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", pg_phase7_env["runtime_url"])
    monkeypatch.setenv("MIGRATION_DATABASE_URL", pg_phase7_env["admin_url"])
    monkeypatch.setenv("SECRET_KEY", "phase7-isolated-test-secret-key-at-least-32-bytes")
    monkeypatch.setenv("REPORT_ENCRYPTION_KEY", pg_phase7_env["aes_key"])
    monkeypatch.setenv("PRIVATE_STORAGE_DIR", str(pg_phase7_env["storage_dir"]))
    get_settings.cache_clear()
    reset_database_engine()
    with TestClient(app) as tc:
        yield tc, pg_phase7_env
    reset_database_engine()
    get_settings.cache_clear()


def _register_patient(client: TestClient, prefix: str) -> dict:
    email = f"{prefix}.{uuid.uuid4().hex[:6]}@synthetic.test"
    res = client.post(
        "/api/auth/register",
        json={
            "email": email,
            "password": "Synthetic#Password2026",
            "full_name": f"Synthetic {prefix}",
            "preferred_language": "en",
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


def _upload_process_and_optionally_confirm(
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
                        "confirmation_notes": "Synthetic test measurement confirmed",
                    }
                    for m in measurements
                ]
            },
        )
        assert conf_res.status_code == 200, conf_res.text
        measurements = conf_res.json()["measurements"]

    return report_id, measurements


def test_longitudinal_multireport_chronological_comparison_filtering_and_alerts(client_env, caplog):
    """
    Tests:
    - Multiple reports belonging to one patient uploaded OUT OF CHRONOLOGICAL ORDER
    - Strict chronological ordering in health-history & Recharts-ready health-trends
    - Historical comparison (previous, latest, absolute change, percentage change, direction)
    - Reference-range abnormal flag + significant change + repeated out-of-range alerts
      with calm non-diagnostic wording (no diagnosis/dosage/prescription claims)
    - Date-range filtering & single-parameter route (`Blood glucose` alias)
    - Zero leakage of medical values in logs
    """
    client, _ = client_env
    pa = _register_patient(client, "long_multi")

    # Upload March first, then January, then April -> tests chronological sorting independent of upload order
    r_mar, _ = _upload_process_and_optionally_confirm(
        client,
        pa["headers"],
        "synthetic_mar.pdf",
        [
            "SYNTHETIC CLINICAL LAB (TEST DATA)",
            "Patient Name: Synthetic Multi",
            "Report Date: 2026-03-10",
            "Hemoglobin 13.0 g/dL 12.0 - 16.5 Normal",
            "Fasting Blood Glucose 118.0 mg/dL 70.0 - 100.0 High",
            "TSH 2.50 mIU/L 0.40 - 4.20 Normal",
        ],
    )
    r_jan, _ = _upload_process_and_optionally_confirm(
        client,
        pa["headers"],
        "synthetic_jan.pdf",
        [
            "SYNTHETIC CLINICAL LAB (TEST DATA)",
            "Patient Name: Synthetic Multi",
            "Report Date: 2026-01-05",
            "Hemoglobin 14.0 g/dL 12.0 - 16.5 Normal",
            "Fasting Blood Glucose 95.0 mg/dL 70.0 - 100.0 Normal",
            "TSH 2.50 mIU/L 0.40 - 4.20 Normal",
        ],
    )
    r_apr, _ = _upload_process_and_optionally_confirm(
        client,
        pa["headers"],
        "synthetic_apr.pdf",
        [
            "SYNTHETIC CLINICAL LAB (TEST DATA)",
            "Patient Name: Synthetic Multi",
            "Report Date: 2026-04-12",
            "Hemoglobin 13.5 g/dL 12.0 - 16.5 Normal",
            "Fasting Blood Glucose 142.0 mg/dL 70.0 - 100.0 High",
            "TSH 2.50 mIU/L 0.40 - 4.20 Normal",
        ],
    )

    caplog.clear()
    with caplog.at_level(logging.INFO):
        hist_res = client.get("/api/patients/me/health-history", headers=pa["headers"])
        assert hist_res.status_code == 200, hist_res.text
        hist = hist_res.json()

        summary_res = client.get("/api/patients/me/health-summary", headers=pa["headers"])
        assert summary_res.status_code == 200, summary_res.text
        summary = summary_res.json()

        trends_res = client.get("/api/patients/me/health-trends", headers=pa["headers"])
        assert trends_res.status_code == 200, trends_res.text
        trends = trends_res.json()

    # Ensure numerical medical values or test names do not leak into INFO logs
    log_text = caplog.text
    assert "142.0" not in log_text
    assert "Hemoglobin" not in log_text

    assert hist["total_reports_considered"] == 3
    assert hist["confirmed_measurements_count"] == 9
    assert hist["excluded_unconfirmed_count"] == 0

    by_param = {p["parameter"]: p for p in hist["parameters"]}

    # Hemoglobin: Jan 14.0 -> Mar 13.0 -> Apr 13.5 (+0.5 vs Mar)
    hb = by_param["Hemoglobin"]
    assert [pt["date_label"] for pt in hb["data_points"]] == ["2026-01-05", "2026-03-10", "2026-04-12"]
    assert [pt["report_id"] for pt in hb["data_points"]] == [str(r_jan), str(r_mar), str(r_apr)]
    assert hb["previous_value"] == 13.0
    assert hb["latest_confirmed_value"] == 13.5
    assert hb["absolute_change"] == 0.5
    assert hb["percentage_change"] == round((0.5 / 13.0) * 100, 2)
    assert hb["direction"] == "increased"
    assert hb["is_latest_outside_reference_range"] is False

    # Glucose: Jan 95 -> Mar 118 -> Apr 142 (+24.0, +20.34%, out of range 2 consecutive times!)
    gluc = by_param["Fasting Blood Glucose"]
    assert gluc["previous_value"] == 118.0
    assert gluc["latest_confirmed_value"] == 142.0
    assert gluc["absolute_change"] == 24.0
    assert gluc["percentage_change"] == round((24.0 / 118.0) * 100, 2)
    assert gluc["direction"] == "increased"
    assert gluc["is_latest_outside_reference_range"] is True
    assert gluc["latest_reference_status"] == "above_reference_range"

    alert_types = {a["alert_type"] for a in gluc["alerts"]}
    assert "outside_reference_range" in alert_types
    assert "significant_change" in alert_types
    assert "repeated_trend" in alert_types
    for a in gluc["alerts"]:
        combined = f"{a['title']} {a['explanation']} {a['guidance']}".lower()
        assert "prescribe" not in combined
        assert "dosage" not in combined
        assert "diagnos" in combined or "healthcare professional" in combined or "doctor" in combined

    # TSH unchanged: 2.50 -> 2.50 -> 2.50
    tsh = by_param["TSH"]
    assert tsh["direction"] == "unchanged"
    assert tsh["absolute_change"] == 0.0
    assert tsh["percentage_change"] == 0.0

    # Check Recharts-ready trends format
    trends_map = {t["parameter"]: t for t in trends["trends"]}
    assert "chart_points" in trends_map["Hemoglobin"]
    pt0 = trends_map["Hemoglobin"]["chart_points"][0]
    assert {"date", "value", "unit", "reference_min", "reference_max", "report_id", "patient_confirmed"}.issubset(pt0.keys())

    # Check single-parameter alias resolution (`Blood glucose` -> `Fasting Blood Glucose`) & date range filter
    param_res = client.get(
        "/api/patients/me/health-history/Blood%20glucose",
        headers=pa["headers"],
        params={"start_date": "2026-02-01", "end_date": "2026-04-01"},
    )
    assert param_res.status_code == 200, param_res.text
    p_series = param_res.json()["series"]
    assert p_series["parameter"] == "Fasting Blood Glucose"
    assert p_series["confirmed_readings_count"] == 1
    assert p_series["missing_historical_measurements"] is True
    assert p_series["direction"] == "single_reading_only"
    assert p_series["data_points"][0]["date_label"] == "2026-03-10"

    # Invalid date range rejected cleanly
    bad_dates = client.get(
        "/api/patients/me/health-history",
        headers=pa["headers"],
        params={"start_date": "2026-05-01", "end_date": "2026-01-01"},
    )
    assert bad_dates.status_code == 400

    # Summary matches tracked counts & alerts
    assert summary["parameters_tracked_count"] == 3
    assert summary["out_of_range_latest_count"] == 1
    assert summary["alerts_count"] == 3


def test_longitudinal_unit_normalization_incompatible_units_unconfirmed_and_missing_history(client_env):
    """
    Tests:
    - Compatible unit conversion (`Fasting Blood Glucose`: mmol/L -> mg/dL) preserves original_value & original_unit
    - Incompatible unit rejection (`Hemoglobin`: g/dL vs U/L) keeps U/L incomparable & excludes from numeric deltas
    - Unconfirmed / low-confidence OCR readings excluded from finalized trends until confirmed via /confirm-extractions
    - Missing parameter historical readings cleanly flagged (`no_confirmed_readings` / `single_reading_only`)
    """
    client, _ = client_env
    pa = _register_patient(client, "long_norm")

    # Upload 2 reports and confirm initial measurements
    r1, _ = _upload_process_and_optionally_confirm(
        client,
        pa["headers"],
        "synthetic_u1.pdf",
        [
            "SYNTHETIC LAB UNIT TEST",
            "Patient Name: Synthetic Norm",
            "Report Date: 2026-02-01",
            "Hemoglobin 14.0 g/dL 12.0 - 16.5 Normal",
            "Fasting Blood Glucose 5.0 mmol/L 3.9 - 5.6 Normal",
        ],
    )
    r2, _ = _upload_process_and_optionally_confirm(
        client,
        pa["headers"],
        "synthetic_u2.pdf",
        [
            "SYNTHETIC LAB UNIT TEST",
            "Patient Name: Synthetic Norm",
            "Report Date: 2026-03-01",
            "Hemoglobin 13.0 g/dL 12.0 - 16.5 Normal",
            "Fasting Blood Glucose 108.1 mg/dL 70.0 - 100.0 High",
        ],
    )

    # Add a 3rd report whose OCR measurements are LEFT UNCONFIRMED initially, plus an incompatible unit confirmed row
    r3_unconf, m3_list = _upload_process_and_optionally_confirm(
        client,
        pa["headers"],
        "synthetic_u3_unconf.pdf",
        [
            "SYNTHETIC LAB UNIT TEST",
            "Patient Name: Synthetic Norm",
            "Report Date: 2026-04-01",
            "Hemoglobin 9.9 g/dL 12.0 - 16.5 Low",
        ],
        confirm_all=False,
    )

    # Insert a confirmed Hemoglobin reading with an incompatible unit (U/L) under RLS to test incompatible-unit handling
    gen = get_db()
    db = next(gen)
    try:
        set_rls_user_context(db, pa["user_id"])
        db.add(
            Measurement(
                patient_id=pa["profile_id"],
                report_id=r2,
                test_name="Hemoglobin",
                numerical_value=45.0,
                original_value_text="45.0",
                unit="U/L",
                reference_min=None,
                reference_max=None,
                reference_range_text=None,
                measured_at=datetime(2026, 3, 15, tzinfo=timezone.utc),
                page_number=1,
                extraction_confidence=95.0,
                needs_manual_confirmation=False,
                patient_confirmed=True,
            )
        )
        db.commit()
    finally:
        try:
            next(gen)
        except StopIteration:
            pass

    res = client.get("/api/patients/me/health-history", headers=pa["headers"], params={"include_unconfirmed": True})
    assert res.status_code == 200, res.text
    body = res.json()
    by_p = {p["parameter"]: p for p in body["parameters"]}

    # 1. Compatible conversion: 5.0 mmol/L -> 90.091 mg/dL, compared to 108.1 mg/dL
    gluc = by_p["Fasting Blood Glucose"]
    assert gluc["canonical_unit"] == "mg/dL"
    pt_mmol = gluc["data_points"][0]
    assert pt_mmol["original_unit"] == "mmol/L"
    assert pt_mmol["original_value"] == 5.0
    assert pt_mmol["original_reference_min"] == 3.9
    assert pt_mmol["original_reference_max"] == 5.6
    assert pt_mmol["unit"] == "mg/dL"
    assert pt_mmol["value"] == round(5.0 * 18.0182, 4)
    assert pt_mmol["comparable"] is True
    assert gluc["previous_value"] == round(5.0 * 18.0182, 4)
    assert gluc["latest_confirmed_value"] == 108.1
    assert gluc["direction"] == "increased"

    # 2. Incompatible unit (45.0 U/L) preserved as non-comparable and excluded from delta; unconfirmed (9.9 g/dL) excluded!
    hb = by_p["Hemoglobin"]
    assert hb["confirmed_readings_count"] == 3  # 2 g/dL + 1 U/L confirmed
    assert hb["comparable_readings_count"] == 2  # only the 2 g/dL readings
    assert hb["incompatible_readings_count"] == 1
    assert hb["excluded_unconfirmed_count"] == 1
    assert hb["latest_confirmed_value"] == 13.0  # 9.9 unconfirmed & 45.0 U/L excluded from finalized trend!
    assert hb["previous_value"] == 14.0
    incomp_pts = [pt for pt in hb["data_points"] if not pt["comparable"]]
    assert len(incomp_pts) == 1
    assert incomp_pts[0]["unit_compatibility_status"] == "incompatible_unit"
    assert any(a["alert_type"] == "incompatible_units" for a in hb["alerts"])
    assert len(hb["excluded_unconfirmed_points"]) == 1
    assert hb["excluded_unconfirmed_points"][0]["included_in_trend"] is False

    # 3. Confirming the unconfirmed OCR measurement brings 9.9 g/dL immediately into finalized trends!
    conf_res = client.post(
        f"/api/reports/{r3_unconf}/confirm-extractions",
        headers=pa["headers"],
        json={
            "confirmations": [
                {"measurement_id": m3_list[0]["id"], "patient_confirmed": True, "confirmation_notes": "Confirmed after review"}
            ]
        },
    )
    assert conf_res.status_code == 200
    after_conf = client.get("/api/patients/me/health-history/Hemoglobin", headers=pa["headers"]).json()["series"]
    assert after_conf["excluded_unconfirmed_count"] == 0
    assert after_conf["latest_confirmed_value"] == 9.9

    # 4. Missing parameter history (Vitamin D never uploaded)
    vitd = client.get("/api/patients/me/health-history/Vitamin%20D", headers=pa["headers"]).json()["series"]
    assert vitd["confirmed_readings_count"] == 0
    assert vitd["missing_historical_measurements"] is True
    assert vitd["direction"] == "no_confirmed_readings"
    assert vitd["latest_confirmed_value"] is None


def test_health_history_matches_documented_condition_across_report_subtypes(client_env):
    """Explicitly equivalent diagnosis labels are compared across different lab report types."""
    client, _ = client_env
    patient = _register_patient(client, "long_categories")

    cbc_report, _ = _upload_process_and_optionally_confirm(
        client,
        patient["headers"],
        "synthetic_cbc.pdf",
        [
            "COMPLETE BLOOD COUNT (CBC)",
            "Patient Name: Synthetic Category",
            "Diagnosis: Type 2 Diabetes Mellitus",
            "Report Date: 2026-02-01",
            "Hemoglobin 14.0 g/dL 12.0 - 16.5 Normal",
        ],
    )
    glucose_report, _ = _upload_process_and_optionally_confirm(
        client,
        patient["headers"],
        "synthetic_glucose.pdf",
        [
            "BLOOD GLUCOSE",
            "Patient Name: Synthetic Category",
            "Diagnosis: T2DM",
            "Report Date: 2026-03-01",
            "Fasting Blood Glucose 115.0 mg/dL 70.0 - 100.0 High",
        ],
    )
    thyroid_report, _ = _upload_process_and_optionally_confirm(
        client,
        patient["headers"],
        "synthetic_thyroid.pdf",
        [
            "THYROID FUNCTION TEST",
            "Patient Name: Synthetic Category",
            "Diagnosis: Hypothyroidism",
            "Report Date: 2026-04-01",
            "TSH 5.20 mIU/L 0.40 - 4.20 High",
        ],
    )

    history = client.get("/api/patients/me/health-history", headers=patient["headers"])
    assert history.status_code == 200, history.text
    points = {
        point["report_id"]: point
        for series in history.json()["parameters"]
        for point in series["data_points"]
    }
    diabetes_key = points[str(cbc_report)]["condition_key"]
    assert diabetes_key == "known:type_2_diabetes"
    assert points[str(glucose_report)]["condition_key"] == diabetes_key
    assert points[str(thyroid_report)]["condition_key"] == "known:hypothyroidism"

    diabetes_history = client.get(
        "/api/patients/me/health-history",
        headers=patient["headers"],
        params={"condition_key": diabetes_key},
    )
    assert diabetes_history.status_code == 200, diabetes_history.text
    cbc_points = [
        point
        for series in diabetes_history.json()["parameters"]
        for point in series["data_points"]
    ]
    assert cbc_points
    assert {point["report_id"] for point in cbc_points} == {str(cbc_report), str(glucose_report)}
    assert {point["condition_key"] for point in cbc_points} == {diabetes_key}


def test_health_history_compares_iron_deficiency_followups_by_exam_date(client_env):
    """Same-patient anemia follow-ups retain actual exam dates and confirmed values."""
    client, _ = client_env
    patient = _register_patient(client, "ananya_follow_up")

    previous_report, _ = _upload_process_and_optionally_confirm(
        client,
        patient["headers"],
        "ananya_previous_cbc.pdf",
        [
            "COMPLETE BLOOD COUNT (CBC)",
            "Patient Name: Ananya Sharma",
            "Patient ID: MG-DEMO-1042",
            "Follow-up of iron deficiency anaemia",
            "Date of Examination: 20 November 2026",
            "Hemoglobin 9.0 g/dL 12.0 - 16.0 Low",
        ],
    )
    current_report, _ = _upload_process_and_optionally_confirm(
        client,
        patient["headers"],
        "ananya_current_cbc.pdf",
        [
            "COMPLETE BLOOD COUNT (CBC)",
            "Patient Name: Ananya Sharma",
            "Patient ID: MG-DEMO-1042",
            "Follow-up of iron deficiency anaemia",
            "Exam Date: 20th December, 2026",
            "Hemoglobin 10.1 g/dL 12.0 - 16.0 Low",
        ],
    )

    response = client.get(
        "/api/patients/me/health-history",
        headers=patient["headers"],
        params={"condition_key": "known:iron_deficiency_anaemia"},
    )
    assert response.status_code == 200, response.text

    hemoglobin = next(
        series for series in response.json()["parameters"]
        if series["parameter"] == "Hemoglobin"
    )
    points = {point["report_id"]: point for point in hemoglobin["data_points"]}
    assert set(points) == {str(previous_report), str(current_report)}
    assert points[str(previous_report)]["original_value"] == 9.0
    assert points[str(current_report)]["original_value"] == 10.1
    assert points[str(previous_report)]["date_label"] == "2026-11-20"
    assert points[str(current_report)]["date_label"] == "2026-12-20"
    assert all(point["patient_confirmed"] for point in points.values())


def test_longitudinal_patient_isolation_rls_and_consent_enforcement(client_env):
    """
    Tests:
    - Patient B cannot view Patient A's health history/summary/trends without consent (403)
    - Calling /me/* without ?patient_id always derives identity strictly from JWT
    - `read_reports` scope alone CANNOT access longitudinal measurements (403)
    - `read_measurements` consent scoped to `target_report_id=r1` shows ONLY r1 even when date/parameter filters ask for more
    - Revoked and expired consents immediately block access (403)
    """
    client, _ = client_env
    pa = _register_patient(client, "long_owner")
    pb = _register_patient(client, "long_reader")

    r1, _ = _upload_process_and_optionally_confirm(
        client,
        pa["headers"],
        "synthetic_r1_shared.pdf",
        [
            "SYNTHETIC CLINICAL LAB",
            "Patient Name: Synthetic Isolation",
            "Report Date: 2026-02-15",
            "Hemoglobin 13.8 g/dL 12.0 - 16.5 Normal",
        ],
    )
    _r2_unshared, _ = _upload_process_and_optionally_confirm(
        client,
        pa["headers"],
        "synthetic_r2_private.pdf",
        [
            "SYNTHETIC CLINICAL LAB",
            "Patient Name: Synthetic Isolation",
            "Report Date: 2026-04-15",
            "Hemoglobin 11.2 g/dL 12.0 - 16.5 Low",
        ],
    )

    # Patient B has NO consent -> 403 across all 4 endpoints when querying Patient A's ID
    for ep in (
        "/api/patients/me/health-history",
        "/api/patients/me/health-history/Hemoglobin",
        "/api/patients/me/health-summary",
        "/api/patients/me/health-trends",
    ):
        denied = client.get(ep, headers=pb["headers"], params={"patient_id": str(pa["profile_id"])})
        assert denied.status_code == 403, f"Expected 403 for {ep}, got {denied.status_code}"

    # Grant read_reports ONLY -> still 403 on longitudinal measurement endpoints
    c_rep = client.post(
        "/api/consents/",
        headers=pa["headers"],
        json={
            "authorized_user_email": pb["email"],
            "access_scope": "read_reports",
            "purpose": "PDF only access",
            "expires_in_hours": 24,
        },
    )
    assert c_rep.status_code == 201
    c_rep_id = c_rep.json()["id"]
    assert (
        client.get(
            "/api/patients/me/health-history",
            headers=pb["headers"],
            params={"patient_id": str(pa["profile_id"])},
        ).status_code
        == 403
    )
    assert client.post(f"/api/consents/{c_rep_id}/revoke", headers=pa["headers"]).status_code == 200

    # Grant scoped `read_measurements` for r1 ONLY -> Patient B can see r1 (13.8), NEVER r2 (11.2)
    c_meas = client.post(
        "/api/consents/",
        headers=pa["headers"],
        json={
            "authorized_user_email": pb["email"],
            "access_scope": "read_measurements",
            "purpose": "Share specific February report trend",
            "target_report_id": str(r1),
            "expires_in_hours": 24,
        },
    )
    assert c_meas.status_code == 201
    c_meas_id = uuid.UUID(c_meas.json()["id"])

    shared_hist = client.get(
        "/api/patients/me/health-trends",
        headers=pb["headers"],
        params={
            "patient_id": str(pa["profile_id"]),
            "start_date": "2026-01-01",
            "end_date": "2026-12-31",
            "parameters": "Hemoglobin",
        },
    )
    assert shared_hist.status_code == 200, shared_hist.text
    s_body = shared_hist.json()
    assert s_body["access_mode"] == "consented_reader"
    assert s_body["confirmed_measurements_count"] == 1
    assert s_body["trends"][0]["latest_confirmed_value"] == 13.8
    assert s_body["trends"][0]["chart_points"][0]["report_id"] == str(r1)

    # Revoke consent -> immediate 403
    assert client.post(f"/api/consents/{c_meas_id}/revoke", headers=pa["headers"]).status_code == 200
    assert (
        client.get(
            "/api/patients/me/health-history",
            headers=pb["headers"],
            params={"patient_id": str(pa["profile_id"])},
        ).status_code
        == 403
    )

    # Expired consent -> immediate 403 (grant new one then backdate expires_at in DB)
    c_exp = client.post(
        "/api/consents/",
        headers=pa["headers"],
        json={
            "authorized_user_email": pb["email"],
            "access_scope": "read_measurements",
            "purpose": "Short-lived share",
            "expires_in_hours": 1,
        },
    )
    assert c_exp.status_code == 201
    c_exp_id = uuid.UUID(c_exp.json()["id"])

    gen = get_db()
    db = next(gen)
    try:
        set_rls_user_context(db, pa["user_id"])
        rec = db.execute(select(ConsentRecord).where(ConsentRecord.id == c_exp_id)).scalar_one()
        rec.expires_at = datetime.now(timezone.utc) - timedelta(minutes=5)
        db.commit()
    finally:
        try:
            next(gen)
        except StopIteration:
            pass

    assert (
        client.get(
            "/api/patients/me/health-summary",
            headers=pb["headers"],
            params={"patient_id": str(pa["profile_id"])},
        ).status_code
        == 403
    )


def test_condition_extraction_rejects_sample_banner_and_supports_explicit_context():
    from app.ai.condition_matching import extract_documented_condition

    sample_banner = extract_documented_condition(
        pages=[
            {
                "text": (
                    "PATIENT MEDICAL REPORT\n"
                    "DIAGNOSIS: HYPOTHYROIDISM | SAMPLE CASE REPORT — ACADEMIC USE\n"
                    "TSH 12.5 mIU/L"
                )
            }
        ]
    )
    assert sample_banner is None

    explicit = extract_documented_condition(
        pages=[{"text": "DIAGNOSIS: HYPOTHYROIDISM"}]
    )
    assert explicit is not None
    assert explicit["condition_key"] == "known:hypothyroidism"

    # Multiline PDF table-style Clinical Context -> known:hypothyroidism
    cond2 = extract_documented_condition(
        pages=[{"text": "Patient ID\nHYP-2026-001\nClinical Context\nPreviously documented\nhypothyroidism\n2. Reason for Testing"}]
    )
    assert cond2 is not None
    assert cond2["condition_key"] == "known:hypothyroidism"

    # 3. Existing aliases & ambiguous/rule-out handling
    cond_dm = extract_documented_condition(
        pages=[{"text": "Final Diagnosis: Known case of Type 2 Diabetes Mellitus"}]
    )
    assert cond_dm is not None
    assert cond_dm["condition_key"] == "known:type_2_diabetes"

    cond_ruleout = extract_documented_condition(
        pages=[{"text": "Clinical Indication: Rule out hypothyroidism"}]
    )
    assert cond_ruleout is None

    cond_missing = extract_documented_condition(
        pages=[{"text": "Routine lab printout without diagnosis"}]
    )
    assert cond_missing is None


def test_condition_filtering_across_history_summary_and_trends_endpoints(client_env):
    client, _ = client_env
    patient = _register_patient(client, "long_cond_filter")

    # Report 1: Explicitly documented Hypothyroidism (21 Dec 2026)
    _upload_process_and_optionally_confirm(
        client,
        patient["headers"],
        "synthetic_hypo_1.pdf",
        [
            "DIAGNOSIS: HYPOTHYROIDISM",
            "Date of Examination",
            "21 December 2026",
            "TSH",
            "12.5 mIU/L",
            "0.4-4.0 mIU/L",
            "Free T4",
            "0.7 ng/dL",
            "0.8-1.8 ng/dL",
        ],
    )
    # Report 2: Multiline Clinical Context Hypothyroidism (22 Dec 2026)
    _upload_process_and_optionally_confirm(
        client,
        patient["headers"],
        "synthetic_hypo_2.pdf",
        [
            "THYROID FUNCTION TEST",
            "Date of Examination",
            "22 December 2026",
            "Clinical Context",
            "Previously documented",
            "hypothyroidism",
            "TSH",
            "11.8 mIU/L",
            "0.4-4.0 mIU/L",
            "Free T4",
            "0.75 ng/dL",
            "0.8-1.8 ng/dL",
        ],
    )
    # Report 3: Unrelated condition (Iron deficiency anaemia)
    _upload_process_and_optionally_confirm(
        client,
        patient["headers"],
        "synthetic_anaemia.pdf",
        [
            "Diagnosis: Iron deficiency anaemia",
            "Report Date: 2026-12-23",
            "Hemoglobin 9.8 g/dL 12.0 - 16.0 Low",
        ],
    )

    # Filter all 3 endpoints by condition_key=known:hypothyroidism
    for ep in (
        "/api/patients/me/health-history",
        "/api/patients/me/health-summary",
        "/api/patients/me/health-trends",
    ):
        resp = client.get(
            ep,
            headers=patient["headers"],
            params={"condition_key": "known:hypothyroidism"},
        )
        assert resp.status_code == 200, f"{ep} failed: {resp.text}"
        body = resp.json()
        assert body["total_reports_considered"] == 2
        assert body["confirmed_measurements_count"] == 4

    trends_body = client.get(
        "/api/patients/me/health-trends",
        headers=patient["headers"],
        params={"condition_key": "known:hypothyroidism"},
    ).json()
    param_names = {t["parameter"] for t in trends_body["trends"]}
    assert param_names == {"Free T4", "TSH"}
    tsh = next(t for t in trends_body["trends"] if t["parameter"] == "TSH")
    assert [(pt["date"], pt["value"]) for pt in tsh["chart_points"]] == [
        ("2026-12-21", 12.5),
        ("2026-12-22", 11.8),
    ]


def test_diabetes_two_visits_hba1c_safeguard_and_third_visit_refresh(client_env):
    """
    Verify Diabetes longitudinal fixture (2026-12-01 vs 2026-12-22):
    - Fasting glucose: 168 -> 142 mg/dL (delta -26)
    - HbA1c: 8.4% -> 8.1% (delta -0.3) with closely-spaced HbA1c safeguard
    - 3rd newly confirmed visit updates trends automatically
    - Query aliases (condition, from_date, to_date) work across endpoints
    """
    client, _ = client_env
    patient = _register_patient(client, "diabetes_track_user")

    _upload_process_and_optionally_confirm(
        client,
        patient["headers"],
        "diabetes_visit_1.pdf",
        [
            "DIABETES PANEL",
            "Diagnosis: Type 2 Diabetes Mellitus",
            "Date of Examination: 2026-12-01",
            "Fasting Blood Glucose 168 mg/dL 70 - 100 High",
            "HbA1c 8.4 % 4.0 - 5.6 High",
        ],
    )
    _upload_process_and_optionally_confirm(
        client,
        patient["headers"],
        "diabetes_visit_2.pdf",
        [
            "DIABETES PANEL",
            "Diagnosis: Type 2 Diabetes Mellitus",
            "Date of Examination: 2026-12-22",
            "Fasting Blood Glucose 142 mg/dL 70 - 100 High",
            "HbA1c 8.1 % 4.0 - 5.6 High",
        ],
    )

    hist = client.get(
        "/api/patients/me/health-history",
        headers=patient["headers"],
        params={"from_date": "2026-12-01", "to_date": "2026-12-31"},
    )
    assert hist.status_code == 200, hist.text
    params_by_name = {p["parameter"]: p for p in hist.json()["parameters"]}

    fbg = params_by_name["Fasting Blood Glucose"]
    assert fbg["previous_value"] == 168.0
    assert fbg["latest_confirmed_value"] == 142.0
    assert fbg["absolute_change"] == -26.0
    assert fbg["direction"] == "decreased"
    assert fbg["consultation_recommended"] is True

    a1c = params_by_name["HbA1c"]
    assert a1c["previous_value"] == 8.4
    assert a1c["latest_confirmed_value"] == 8.1
    assert a1c["absolute_change"] == -0.3
    assert a1c["clinical_change_assessment"] == "clinically_uncertain"
    assert "2-3 months" in a1c["change_insight_text"]

    # 3rd visit uploaded & confirmed -> automatically reflected on refresh
    _upload_process_and_optionally_confirm(
        client,
        patient["headers"],
        "diabetes_visit_3.pdf",
        [
            "DIABETES PANEL",
            "Diagnosis: Type 2 Diabetes Mellitus",
            "Date of Examination: 2027-03-25",
            "Fasting Blood Glucose 118 mg/dL 70 - 100 High",
            "HbA1c 7.2 % 4.0 - 5.6 High",
        ],
    )
    trends = client.get("/api/patients/me/health-trends", headers=patient["headers"])
    assert trends.status_code == 200
    fbg_trend = next(t for t in trends.json()["trends"] if t["parameter"] == "Fasting Blood Glucose")
    assert len(fbg_trend["chart_points"]) == 3
    assert fbg_trend["latest_confirmed_value"] == 118.0


def test_unconfirmed_measurements_returned_by_default_and_filtered_by_confirmed_only(client_env):
    """Verify default endpoints include awaiting_confirmation points and ?confirmed_only=true hides them."""
    client, _ = client_env
    patient = _register_patient(client, "pending_track_user")

    _upload_process_and_optionally_confirm(
        client,
        patient["headers"],
        "pending_diabetes_1.pdf",
        [
            "DIABETES PANEL",
            "Diagnosis: Type 2 Diabetes Mellitus",
            "Date of Examination: 2026-12-01",
            "Fasting Blood Glucose 168 mg/dL 70 - 99 High",
        ],
        confirm_all=False,
    )

    # Default: includes awaiting_confirmation point in chart_points & excluded_unconfirmed_points
    tr_default = client.get("/api/patients/me/health-trends", headers=patient["headers"])
    assert tr_default.status_code == 200
    fbg_def = next(t for t in tr_default.json()["trends"] if t["parameter"] == "Fasting Blood Glucose")
    assert len(fbg_def["chart_points"]) == 1
    assert fbg_def["chart_points"][0]["is_confirmed"] is False
    assert fbg_def["chart_points"][0]["verification_status"] == "awaiting_confirmation"

    # confirmed_only=true: excludes unconfirmed points
    tr_conf = client.get(
        "/api/patients/me/health-trends",
        headers=patient["headers"],
        params={"confirmed_only": "true"},
    )
    assert tr_conf.status_code == 200
    fbg_conf = next(t for t in tr_conf.json()["trends"] if t["parameter"] == "Fasting Blood Glucose")
    assert len(fbg_conf["chart_points"]) == 0


def test_non_numerical_radiology_and_other_reports_appear_in_report_timeline(client_env):
    """Verify non-numerical reports (e.g., Radiology CT) appear dynamically in report_timeline alongside lab reports."""
    client, _ = client_env
    patient = _register_patient(client, "universal_track_user")

    # 1. Lab report
    _upload_process_and_optionally_confirm(
        client,
        patient["headers"],
        "lft_report.pdf",
        [
            "LIVER FUNCTION TEST (LFT)",
            "Date of Examination: 2026-12-10",
            "ALT (SGPT) 68 U/L 7 - 56 High",
        ],
    )
    # 2. Radiology report (no numerical measurements)
    _upload_process_and_optionally_confirm(
        client,
        patient["headers"],
        "ct_sinus.pdf",
        [
            "CT SCAN PARANASAL SINUSES",
            "Study Date: 2026-12-18",
            "Clinical Indication: Chronic headache and nasal congestion.",
            "Findings: Mild mucosal thickening in bilateral maxillary sinuses.",
            "Impression: Mild bilateral maxillary sinusitis.",
        ],
        confirm_all=False,
    )

    hist = client.get("/api/patients/me/health-history", headers=patient["headers"])
    assert hist.status_code == 200, hist.text
    timeline = hist.json()["report_timeline"]
    assert len(timeline) == 2
    rad = next(item for item in timeline if item["report_category"] == "radiology")
    assert rad["measurements_count"] == 0
    assert rad["findings_summary"] and "sinusitis" in rad["findings_summary"].lower()
