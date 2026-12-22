"""Tests for the isolated AI-powered 8-Section Patient-Friendly Medical Report Guide."""

from dataclasses import asdict

import pytest
from fastapi.testclient import TestClient

from app.ai.patient_friendly_guide import (
    _classify_value,
    build_patient_friendly_guide,
    load_patient_friendly_kb,
)
from app.core.security import get_current_user
from app.database.connection import get_db
from app.main import app


EXPECTED_CONDITIONS = {
    "hypothyroidism",
    "hyperthyroidism",
    "diabetes",
    "anaemia",
    "high_cholesterol",
    "kidney_related",
    "liver_related",
    "vitamin_deficiency",
    "blood_pressure",
}

EXPECTED_SECTIONS = {
    "section_1_condition",
    "section_2_symptoms",
    "section_3_test_results",
    "section_4_treatment",
    "section_5_food_lifestyle",
    "section_6_follow_up",
    "section_7_outlook",
    "section_8_final_message",
}


class _DummyUser:
    id = "00000000-0000-0000-0000-000000000001"
    email = "guide-test@example.invalid"


class _DummyDB:
    """Minimal no-op DB stub for pure manual guide endpoint tests."""

    def add(self, obj):  # noqa: D401
        pass

    def commit(self):
        pass

    def flush(self):
        pass

    def rollback(self):
        pass

    def close(self):
        pass


def test_kb_contains_all_9_conditions_and_8_sections():
    kb = load_patient_friendly_kb()
    assert kb["kb_version"] == "pf-guide-v1.0.0"
    assert EXPECTED_CONDITIONS.issubset(set(kb["conditions"].keys()))

    for cond_key in EXPECTED_CONDITIONS:
        result = build_patient_friendly_guide(
            test_items=[],
            reported_condition=cond_key,
        )
        payload = asdict(result)
        assert payload["detected_condition_key"] == cond_key
        assert payload["is_confirmed_diagnosis"] is False
        assert EXPECTED_SECTIONS.issubset(set(payload.keys()))
        assert payload["section_1_condition"]["title"]
        assert payload["section_6_follow_up"]
        assert payload["section_7_outlook"]
        assert payload["section_8_final_message"]
        # Ensure no dosage prescription wording appears
        treatment_text = " ".join(payload["section_4_treatment"]).lower()
        assert "mg/day" not in treatment_text
        assert "take 2 tablets" not in treatment_text


def test_classify_value_normal_borderline_abnormal_unknown():
    assert _classify_value(13.5, 12.0, 16.0)[0] == "normal"
    # Span is 4.0, 10% margin = 0.4 -> 11.7 is borderline low, 16.3 is borderline high
    assert _classify_value(11.7, 12.0, 16.0)[0] == "borderline"
    assert _classify_value(16.3, 12.0, 16.0)[0] == "borderline"
    assert _classify_value(9.2, 12.0, 16.0)[0] == "abnormal"
    assert _classify_value(18.0, 12.0, 16.0)[0] == "abnormal"
    # Missing range must never be guessed
    status, label, _ = _classify_value(13.5, None, None)
    assert status == "unknown"
    assert label == "Range Not Provided"


def test_hypothyroidism_auto_detection_from_high_tsh():
    result = build_patient_friendly_guide(
        test_items=[
            {
                "test_name": "TSH",
                "value": 8.4,
                "unit": "mIU/L",
                "reference_range_text": "0.4 - 4.0",
            }
        ]
    )
    assert result.detected_condition_key == "hypothyroidism"
    assert result.is_confirmed_diagnosis is False
    assert result.section_2_symptoms == []
    assert len(result.section_3_test_results) == 1
    assert result.section_3_test_results[0].status == "abnormal"


def test_anaemia_auto_detection_from_low_hemoglobin():
    result = build_patient_friendly_guide(
        test_items=[
            {
                "test_name": "Hemoglobin",
                "value": 9.2,
                "unit": "g/dL",
                "reference_min": 12.0,
                "reference_max": 16.0,
            }
        ]
    )
    assert result.detected_condition_key == "anaemia"
    assert result.is_confirmed_diagnosis is False
    assert result.section_3_test_results[0].status == "abnormal"


def test_urgent_notice_triggers_on_extreme_deviation():
    # High extreme: >= 2.5 * ref_max
    high_res = build_patient_friendly_guide(
        test_items=[
            {
                "test_name": "TSH",
                "value": 15.0,
                "unit": "mIU/L",
                "reference_min": 0.4,
                "reference_max": 4.0,
            }
        ]
    )
    assert high_res.urgent_notice is not None
    assert "112" in high_res.urgent_notice

    # Low extreme: <= 0.45 * ref_min
    low_res = build_patient_friendly_guide(
        test_items=[
            {
                "test_name": "Hemoglobin",
                "value": 4.8,
                "unit": "g/dL",
                "reference_min": 12.0,
                "reference_max": 16.0,
            }
        ]
    )
    assert low_res.urgent_notice is not None
    assert "112" in low_res.urgent_notice


def test_missing_range_never_invents_normal_range():
    result = build_patient_friendly_guide(
        test_items=[{"test_name": "Ferritin", "value": 42, "unit": "ng/mL"}]
    )
    row = result.section_3_test_results[0]
    assert row.normal_range == "Not provided"
    assert row.status == "unknown"
    assert row.status_label == "Range Not Provided"


def test_unauthenticated_requests_rejected():
    client = TestClient(app)
    assert client.get("/api/patient-guide/conditions").status_code == 401
    assert (
        client.post(
            "/api/patient-guide/analyze-values",
            json={"tests": [{"test_name": "TSH", "value": 6.5}]},
        ).status_code
        == 401
    )


def test_authenticated_conditions_and_manual_analyze_endpoints(monkeypatch):
    def _override_user():
        return _DummyUser()

    def _override_db():
        yield _DummyDB()

    monkeypatch.setattr("app.api.patient_guide.record_audit_log", lambda *args, **kwargs: None)
    app.dependency_overrides[get_current_user] = _override_user
    app.dependency_overrides[get_db] = _override_db
    try:
        client = TestClient(app)

        cond_resp = client.get("/api/patient-guide/conditions")
        assert cond_resp.status_code == 200
        cond_data = cond_resp.json()
        keys = {c["key"] for c in cond_data["conditions"]}
        assert EXPECTED_CONDITIONS.issubset(keys)

        empty_resp = client.post("/api/patient-guide/analyze-values", json={"tests": []})
        assert empty_resp.status_code == 422

        ok_resp = client.post(
            "/api/patient-guide/analyze-values",
            json={
                "symptoms": ["tiredness"],
                "tests": [
                    {
                        "test_name": "TSH",
                        "value": 8.4,
                        "unit": "mIU/L",
                        "reference_range_text": "0.4 - 4.0",
                    }
                ],
            },
        )
        assert ok_resp.status_code == 200
        body = ok_resp.json()
        assert body["detected_condition_key"] == "hypothyroidism"
        assert body["is_confirmed_diagnosis"] is False
        assert EXPECTED_SECTIONS.issubset(set(body.keys()))
        assert body["section_2_symptoms"][0]["symptom"] == "tiredness"
    finally:
        app.dependency_overrides.clear()
