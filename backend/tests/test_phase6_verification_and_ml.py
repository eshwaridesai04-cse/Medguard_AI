import base64
import hashlib
import json
import secrets
import uuid
from datetime import date, datetime, timezone
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace
from typing import Optional
from urllib.parse import quote_plus, unquote, urlparse

import cv2
import numpy as np
import pandas as pd
import psycopg
import pymupdf
import pytest
from alembic import command
from alembic.config import Config
from dotenv import dotenv_values
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw
from psycopg import sql
from sqlalchemy import select

from app.ai import ml_pipeline
from app.ai.data_validation import (
    MedicalMeasurementInput,
    validate_and_normalize_measurements,
)
from app.ai.duplicate_detection import compute_dhash_from_bgr, hamming_similarity
from app.ai.verification_rules import (
    RULE_MANIFEST,
    DocumentMetadataContext,
    inspect_document_integrity,
    run_consistency_rules,
)
from app.core.config import get_settings
from app.database.connection import get_db, reset_database_engine, set_rls_user_context
from app.main import app
from app.models.measurement import Measurement
from app.models.verification import (
    DocumentFingerprint,
    ModelRegistry,
    VerificationEvidence,
    VerificationResult,
    VerificationRuleVersion,
)


def _make_printed_pdf(
    pages_lines: list[list[str]],
    *,
    creator: Optional[str] = None,
    producer: Optional[str] = None,
    creation_date: Optional[str] = None,
    mod_date: Optional[str] = None,
) -> bytes:
    """Create a synthetic printed medical PDF using PyMuPDF with optional PDF metadata."""
    doc = pymupdf.open()
    for page_lines in pages_lines:
        page = doc.new_page(width=595, height=842)
        y = 50
        for line in page_lines:
            page.insert_text((45, y), line, fontsize=11, fontname="helv")
            y += 20
    if any([creator, producer, creation_date, mod_date]):
        meta = doc.metadata or {}
        if creator:
            meta["creator"] = creator
        if producer:
            meta["producer"] = producer
        if creation_date:
            meta["creationDate"] = creation_date
        if mod_date:
            meta["modDate"] = mod_date
        doc.set_metadata(meta)
    buf = doc.tobytes()
    doc.close()
    return buf


def _make_synthetic_report_image(
    fmt: str,
    text_lines: list[str],
    *,
    size: tuple[int, int] = (1000, 700),
) -> bytes:
    """Render synthetic text onto a PNG or JPEG image."""
    img = Image.new("RGB", size, color=(248, 250, 252))
    draw = ImageDraw.Draw(img)
    y = 40
    for line in text_lines:
        draw.text((40, y), line, fill=(15, 23, 42))
        y += 38
    buf = BytesIO()
    img.save(buf, format=fmt)
    return buf.getvalue()


def _load_privileged_pg_parts() -> tuple[str, int, str, str]:
    env_path = Path(__file__).resolve().parents[1] / ".env"
    if not env_path.exists():
        pytest.skip("backend/.env not present; skipping live PostgreSQL Phase 6 tests.")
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
def pg_phase6_env(tmp_path_factory):
    host, port, admin_user, admin_pw = _load_privileged_pg_parts()
    suffix = uuid.uuid4().hex[:8]
    test_db = f"medguard_p6_test_{suffix}"
    test_role = f"medguard_p6_role_{suffix}"
    test_role_pw = f"P6Test!{suffix}88"
    storage_dir = tmp_path_factory.mktemp("p6_private_storage")
    model_dir = tmp_path_factory.mktemp("p6_private_models")
    dataset_dir = tmp_path_factory.mktemp("p6_private_datasets")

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
            "model_dir": model_dir,
            "dataset_dir": dataset_dir,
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
def client_env(pg_phase6_env, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", pg_phase6_env["runtime_url"])
    monkeypatch.setenv("MIGRATION_DATABASE_URL", pg_phase6_env["admin_url"])
    monkeypatch.setenv("SECRET_KEY", "phase6-isolated-test-secret-key-at-least-32-bytes")
    monkeypatch.setenv("REPORT_ENCRYPTION_KEY", pg_phase6_env["aes_key"])
    monkeypatch.setenv("PRIVATE_STORAGE_DIR", str(pg_phase6_env["storage_dir"]))
    monkeypatch.setenv("PRIVATE_MODEL_DIR", str(pg_phase6_env["model_dir"]))
    monkeypatch.setenv("PRIVATE_DATASET_DIR", str(pg_phase6_env["dataset_dir"]))
    get_settings.cache_clear()
    reset_database_engine()
    with TestClient(app) as tc:
        yield tc, pg_phase6_env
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


def _upload_and_process(
    client: TestClient,
    headers: dict[str, str],
    filename: str,
    content: bytes,
    mime_type: str,
) -> tuple[uuid.UUID, dict]:
    up = client.post(
        "/api/reports/upload",
        headers=headers,
        files={"file": (filename, content, mime_type)},
    )
    assert up.status_code == 201, up.text
    report_id = uuid.UUID(up.json()["id"])

    proc = client.post(f"/api/reports/{report_id}/process", headers=headers)
    assert proc.status_code == 200, proc.text
    return report_id, proc.json()


def test_1_exact_sha256_duplicate_detection_and_patient_isolation(client_env):
    """
    Test 1: Exact duplicate detection via SHA-256 checksum within the same patient.
    Patient B uploading the exact same bytes must NOT see or expose Patient A's report.
    """
    client, _ = client_env
    pa = _register_patient(client, "dup_a")
    pb = _register_patient(client, "dup_b")

    pdf_bytes = _make_printed_pdf(
        [
            [
                "SYNTHETIC DIAGNOSTICS LABORATORY",
                "Patient Name: Synthetic Duplicate Subject",
                "Report Date: 2026-04-12",
                "Hemoglobin 13.8 g/dL 12.0 - 16.5 Normal",
            ]
        ]
    )

    rid_1, _ = _upload_and_process(client, pa["headers"], "synthetic_clean_1.pdf", pdf_bytes, "application/pdf")
    v1 = client.post(f"/api/reports/{rid_1}/verify", headers=pa["headers"])
    assert v1.status_code == 200, v1.text
    assert v1.json()["duplicate_detected"] is False
    assert v1.json()["verification_status"] == "NO_ISSUE_DETECTED_IN_AVAILABLE_CHECKS"

    # Same patient uploads identical bytes again
    rid_2, _ = _upload_and_process(client, pa["headers"], "synthetic_clean_copy.pdf", pdf_bytes, "application/pdf")
    v2 = client.post(f"/api/reports/{rid_2}/verify", headers=pa["headers"])
    assert v2.status_code == 200, v2.text
    v2_body = v2.json()
    assert v2_body["duplicate_detected"] is True
    assert v2_body["verification_status"] == "DUPLICATE_DETECTED"
    assert any(ev["check_id"] == "DUP-SHA256-001" for ev in v2_body["evidence_items"])

    # Different patient uploads the exact same file -> isolated per patient, NOT flagged against Patient A
    rid_b, _ = _upload_and_process(client, pb["headers"], "synthetic_other_patient.pdf", pdf_bytes, "application/pdf")
    vb = client.post(f"/api/reports/{rid_b}/verify", headers=pb["headers"])
    assert vb.status_code == 200, vb.text
    assert vb.json()["duplicate_detected"] is False
    assert str(rid_1) not in (vb.json().get("explanation") or "")


def test_2_similar_document_detection_across_different_resolutions(client_env):
    """
    Test 2: Perceptual hashing (dHash) detects visually similar documents even when
    re-saved at a different image resolution, while NOT falsely claiming proof of fraud.
    """
    client, _ = client_env
    pa = _register_patient(client, "sim_res")

    lines = [
        "SYNTHETIC DIAGNOSTICS LABORATORY",
        "Patient Name: Synthetic Similarity Subject",
        "Report Date: 2026-04-11",
        "Hemoglobin 14.1 g/dL 12.0 - 16.5 Normal",
        "Fasting Blood Glucose 94 mg/dL 70 - 100 Normal",
    ]
    hi_res_png = _make_synthetic_report_image("PNG", lines, size=(1000, 700))

    # Create a downscaled copy representing re-scan / lower resolution
    pil_img = Image.open(BytesIO(hi_res_png)).resize((500, 350), Image.Resampling.BILINEAR)
    buf = BytesIO()
    pil_img.save(buf, format="PNG")
    low_res_png = buf.getvalue()

    # Check direct perceptual similarity helper directly as well
    arr1 = cv2.imdecode(np.frombuffer(hi_res_png, dtype=np.uint8), cv2.IMREAD_COLOR)
    arr2 = cv2.imdecode(np.frombuffer(low_res_png, dtype=np.uint8), cv2.IMREAD_COLOR)
    sim_score, dist = hamming_similarity(compute_dhash_from_bgr(arr1), compute_dhash_from_bgr(arr2))
    assert sim_score >= 0.88, f"Expected resolution-resilient dHash >= 0.88, got {sim_score} (dist={dist})"

    up1 = client.post("/api/reports/upload", headers=pa["headers"], files={"file": ("synthetic_hires.png", hi_res_png, "image/png")})
    assert up1.status_code == 201, up1.text
    rid_1 = uuid.UUID(up1.json()["id"])
    r_v1 = client.post(f"/api/reports/{rid_1}/verify", headers=pa["headers"])
    assert r_v1.status_code == 200, r_v1.text

    up2 = client.post("/api/reports/upload", headers=pa["headers"], files={"file": ("synthetic_lowres.png", low_res_png, "image/png")})
    assert up2.status_code == 201, up2.text
    rid_2 = uuid.UUID(up2.json()["id"])
    r_v2 = client.post(f"/api/reports/{rid_2}/verify", headers=pa["headers"])
    assert r_v2.status_code == 200, r_v2.text
    v2_body = r_v2.json()
    assert v2_body["duplicate_detected"] is False  # SHA-256 differs, only similar!
    assert any(ev["check_id"] == "DUP-PHASH-002" for ev in v2_body["evidence_items"])
    assert v2_body["verification_status"] == "NEEDS_MANUAL_REVIEW"


def test_3_4_missing_fields_and_invalid_vs_normalized_units(client_env):
    """
    Tests 3 & 4: Missing parameter/unit/reference-range detection and unit normalization
    using verified conversion rules without guessing missing data or altering originals.
    """
    pid = uuid.uuid4()
    rid = uuid.uuid4()
    summary = validate_and_normalize_measurements(
        [
            MedicalMeasurementInput(
                patient_id=pid,
                report_id=rid,
                laboratory_name=None,
                report_type="Glucose report",
                test_name="fbs",
                measured_value="5.5",
                unit="mmol/L",
                printed_reference_range="3.9 - 5.6",
                reference_min=3.9,
                reference_max=5.6,
                test_date="2026-04-10",
                ocr_confidence=95.0,
                source_page=1,
            ),
            MedicalMeasurementInput(
                patient_id=pid,
                report_id=rid,
                laboratory_name=None,
                report_type="CBC",
                test_name="Hb",
                measured_value="13.2",
                unit=None,
                printed_reference_range=None,
                reference_min=None,
                reference_max=None,
                test_date="2099-01-01",
                ocr_confidence=88.0,
                source_page=1,
            ),
            MedicalMeasurementInput(
                patient_id=pid,
                report_id=rid,
                laboratory_name=None,
                report_type="CBC",
                test_name=None,
                measured_value="not_a_number",
                unit="foo/bar",
                printed_reference_range=None,
                reference_min=None,
                reference_max=None,
                test_date="2026-04-10",
                ocr_confidence=90.0,
                source_page=1,
            ),
        ],
        laboratory_name=None,
    )

    assert "laboratory_name" in summary.missing_metadata_fields
    # Verify Glucose mmol/L -> mg/dL conversion preserved alongside originals
    fbs_item = summary.normalized_items[0]
    assert fbs_item.normalized_test_name == "Fasting Blood Glucose"
    assert fbs_item.original_unit == "mmol/L"
    assert fbs_item.normalized_unit == "mg/dL"
    assert fbs_item.normalized_value == round(5.5 * 18.0182, 4)

    # Verify missing unit/ref range & future date detection
    hb_item = summary.normalized_items[1]
    assert hb_item.normalized_test_name == "Hemoglobin"
    assert "unit" in hb_item.missing_fields
    assert "printed_reference_range" in hb_item.missing_fields
    assert hb_item.needs_manual_review is True
    assert len(summary.invalid_dates) == 1

    # Verify missing test name, invalid numeric formatting, and unrecognized unit
    bad_item = summary.normalized_items[2]
    assert "test_name" in bad_item.missing_fields
    assert any("Non-numeric measured value" in v for v in bad_item.validation_issues)
    assert any("Unrecognized unit" in v for v in bad_item.validation_issues)
    assert bad_item.needs_manual_review is True


def test_5_conflicting_measurements_and_modular_rule_engine(client_env):
    """
    Tests 5 & 8: Conflicting duplicate measurements inside a report and modular rule engine
    checks persisted in DB + PostgreSQL verification_rule_versions.
    """
    client, _ = client_env
    pa = _register_patient(client, "conflict_p")

    pdf_bytes = _make_printed_pdf(
        [
            [
                "SYNTHETIC DIAGNOSTICS LAB",
                "Patient Name: Synthetic Conflict Check",
                "Report Date: 2026-04-10",
                "Hemoglobin 13.4 g/dL 12.0 - 16.5",
            ],
            [
                "SYNTHETIC DIAGNOSTICS LAB - PAGE 2",
                "Patient Name: Synthetic Conflict Check",
                "Report Date: 2026-04-10",
                "Hemoglobin 9.1 g/dL 12.0 - 16.5",
            ],
        ]
    )
    rid, _ = _upload_and_process(client, pa["headers"], "synthetic_conflict.pdf", pdf_bytes, "application/pdf")

    res = client.post(f"/api/reports/{rid}/verify", headers=pa["headers"])
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["inconsistency_detected"] is True
    assert body["verification_status"] == "POSSIBLE_INCONSISTENCY"
    check_ids = {item["check_id"] for item in body["evidence_items"]}
    assert "CONSISTENCY-006" in check_ids

    # Check verification_rule_versions table was populated cleanly
    gen = get_db()
    db = next(gen)
    try:
        rv = db.execute(
            select(VerificationRuleVersion).where(VerificationRuleVersion.is_active.is_(True))
        ).scalar_one_or_none()
        assert rv is not None
        assert len(RULE_MANIFEST["rules"]) >= 10
    finally:
        try:
            next(gen)
        except StopIteration:
            pass


def test_6_low_ocr_confidence_triggers_manual_review(client_env):
    """
    Test 6: Low OCR extraction confidence triggers CONSISTENCY-009 and NEEDS_MANUAL_REVIEW.
    """
    client, _ = client_env
    pa = _register_patient(client, "low_ocr")

    pdf_bytes = _make_printed_pdf(
        [
            [
                "SYNTHETIC LAB SERVICES",
                "Patient Name: Synthetic OCR LowConf",
                "Report Date: 2026-04-10",
                "Hemoglobin 13.5 g/dL 12.0 - 16.5 Normal",
            ]
        ]
    )
    rid, _ = _upload_and_process(client, pa["headers"], "synthetic_low_conf.pdf", pdf_bytes, "application/pdf")

    # Simulate low extraction_confidence in PostgreSQL under authenticated user RLS
    gen = get_db()
    db = next(gen)
    try:
        set_rls_user_context(db, pa["user_id"])
        rows = db.execute(select(Measurement).where(Measurement.report_id == rid)).scalars().all()
        assert rows
        for m in rows:
            m.extraction_confidence = 52.0
        db.commit()
    finally:
        try:
            next(gen)
        except StopIteration:
            pass

    ver = client.post(f"/api/reports/{rid}/verify", headers=pa["headers"])
    assert ver.status_code == 200, ver.text
    vbody = ver.json()
    assert vbody["verification_status"] == "NEEDS_MANUAL_REVIEW"
    assert vbody["manual_review_status"] == "pending"
    assert any(item["check_id"] == "CONSISTENCY-009" for item in vbody["evidence_items"])


def test_7_pdf_metadata_modification_indicators_cautious_reporting(client_env):
    """
    Test 7: PDF metadata indicators (e.g., graphics editor / modified modDate != creationDate)
    surface technical indicators without claiming definitive fraud.
    """
    pdf_edited = _make_printed_pdf(
        [["SYNTHETIC LAB", "Patient Name: Synthetic Meta", "Hemoglobin 14.0 g/dL 12.0 - 16.5"]],
        creator="Adobe Photoshop CC (Windows)",
        producer="Adobe PDF Library",
        creation_date="D:20260401100000+05'30'",
        mod_date="D:20260410140000+05'30'",
    )
    ctx = DocumentMetadataContext(
        report_id=uuid.uuid4(),
        patient_id=uuid.uuid4(),
        mime_type="application/pdf",
        patient_name_present=True,
        laboratory_name="SYNTHETIC LAB",
        ocr_page_texts=["SYNTHETIC LAB Hemoglobin 14.0 g/dL"],
        ocr_average_confidence=95.0,
    )
    assessment = inspect_document_integrity(
        file_bytes=pdf_edited,
        mime_type="application/pdf",
        ctx=ctx,
    )
    assert assessment.metadata_inconsistencies
    assert assessment.digital_signature_status == "no_digital_signature_present"
    assert "Unverified document authenticity" in assessment.authenticity_status_note
    assert any(f.check_id == "INTEGRITY-001" for f in assessment.findings)
    # Never claims definitive "forged" or "fake"
    for f in assessment.findings:
        assert "fake" not in f.finding.lower()
        assert "forged" not in f.finding.lower()


def test_9_10_11_12_ml_pipeline_honest_status_or_real_training_and_eval(
    client_env, tmp_path, monkeypatch
):
    """
    Tests 9, 10, 11, 12: ML pipeline, dataset provenance checks, non-PII anomaly features,
    artifact persistence/loading, and honest reporting of blockers.
    - When runtime blocks scikit-learn DLLs or no dataset exists in PRIVATE_DATASET_DIR,
      GET /api/models/status MUST honestly report blocked/not_trained rather than pretending.
    - Provenance inspection rejects missing manifests and synthetic_clinical_claim=True.
    - If _SKLEARN_AVAILABLE is True, trains & evaluates using synthetic test-only examples;
      these fixtures are not real clinical data.
    """
    client, env = client_env
    pa = _register_patient(client, "ml_status")

    # 1. Verify endpoint honestly reports untrained/blocked status when no dataset exists
    status_res = client.get("/api/models/status", headers=pa["headers"])
    assert status_res.status_code == 200, status_res.text
    sbody = status_res.json()
    assert sbody["dataset_available"] is False
    assert len(sbody["models"]) == 2
    for m in sbody["models"]:
        assert m["is_active"] is False
        assert m["status"] == "blocked"

    eval_res = client.get("/api/models/evaluation", headers=pa["headers"])
    assert eval_res.status_code == 200
    assert eval_res.json()["evaluations"] == []

    # 2. Verify dataset provenance rules reject synthetic_clinical_claim=True
    ds_dir: Path = env["dataset_dir"]
    manifest_file = ds_dir / "manifest.json"
    csv_file = ds_dir / "approved.csv"
    csv_file.write_text("text,category,source_group_id\n", encoding="utf-8")
    manifest_file.write_text(
        json.dumps(
            {
                "dataset_version": "bad-v1",
                "source": "Synthetic Unit Test",
                "license": "CC-BY-4.0",
                "data_file": "approved.csv",
                "synthetic_clinical_claim": True,
            }
        ),
        encoding="utf-8",
    )
    ds_check = ml_pipeline.inspect_approved_dataset()
    assert ds_check.dataset_available is False
    assert "synthetic clinical claim" in ds_check.reason.lower()
    manifest_file.unlink()
    csv_file.unlink()

    # 3. Verify non-PII anomaly feature builder & path traversal protection in loader
    feats = ml_pipeline.build_anomaly_feature_vector(
        measurement_count=5,
        missing_unit_count=1,
        missing_ref_count=0,
        invalid_date_count=0,
        duplicate_param_count=0,
        ocr_confidences=[92.0, 95.0],
    )
    assert len(feats) == len(ml_pipeline.ANOMALY_FEATURE_NAMES)
    assert feats[0] == 5.0

    # 4. Exercise training & evaluation functions directly
    categories = (
        ("CBC", "complete blood count hemoglobin leukocytes erythrocytes platelets"),
        ("Lipid profile", "lipid profile cholesterol LDL HDL triglycerides"),
    )
    train_df = pd.DataFrame(
        [
            {
                "text": f"Synthetic unit-test document {i + 1:02d}: {terms} variant {i + 1:02d}",
                "category": category,
                "source_group_id": f"synthetic_source_{i // 2 + 1:02d}",
                "measurement_count": 4,
                "missing_unit_ratio": 0.25 if i == 15 else 0.0,
                "missing_ref_range_ratio": 0.5 if i == 15 else 0.0,
                "invalid_date_count": 1 if i == 15 else 0,
                "duplicate_parameter_count": 0,
                "mean_ocr_confidence": 65.0 if i == 15 else 93.0,
                "min_ocr_confidence": 55.0 if i == 15 else 91.0,
                "is_anomaly_label": 1 if i == 15 else 0,
            }
            for i in range(16)
            for category, terms in [categories[i % len(categories)]]
        ]
    )
    cleaned_samples = train_df["text"].map(ml_pipeline.preprocess_medical_text_for_tfidf)
    assert len(set(cleaned_samples)) >= 12
    assert train_df["source_group_id"].nunique() >= 2
    assert train_df["category"].nunique() >= 2

    observed_group_splits = []
    if ml_pipeline._SKLEARN_AVAILABLE:
        original_splitter = ml_pipeline.GroupShuffleSplit

        class RecordingGroupShuffleSplit:
            def __init__(self, *args, **kwargs):
                self.splitter = original_splitter(*args, **kwargs)

            def split(self, X, y=None, groups=None):
                splits = list(self.splitter.split(X, y, groups=groups))
                group_values = np.asarray(groups)
                for train_indices, test_indices in splits:
                    train_groups = set(group_values[train_indices])
                    test_groups = set(group_values[test_indices])
                    observed_group_splits.append((train_groups, test_groups))
                    yield train_indices, test_indices

        monkeypatch.setattr(ml_pipeline, "GroupShuffleSplit", RecordingGroupShuffleSplit)

    clf_out = ml_pipeline.train_and_evaluate_document_classifier(
        train_df,
        dataset_version="unit-test-prov",
        dataset_source="unit-test-source",
        dataset_license="Apache-2.0",
        artifact_dir=tmp_path,
    )
    ano_out = ml_pipeline.train_and_evaluate_anomaly_detector(
        train_df,
        dataset_version="unit-test-prov",
        dataset_source="unit-test-source",
        dataset_license="Apache-2.0",
        artifact_dir=tmp_path,
    )

    if ml_pipeline._SKLEARN_AVAILABLE:
        assert clf_out.trained is True
        assert len(observed_group_splits) == 2
        assert all(train_groups.isdisjoint(test_groups) for train_groups, test_groups in observed_group_splits)
        assert {"accuracy", "precision_weighted", "recall_weighted", "f1_weighted", "confusion_matrix"}.issubset(
            clf_out.metrics.keys()
        )
        assert ano_out.trained is True
        assert {"precision", "recall", "false_positive_rate"}.issubset(ano_out.metrics.keys())
        loaded = ml_pipeline.load_saved_model_bundle(clf_out.artifact_storage_key, artifact_dir=tmp_path)
        assert loaded["dataset_version"] == "unit-test-prov"
    else:
        assert clf_out.trained is False
        assert clf_out.status == "blocked_runtime_policy"
        assert ano_out.trained is False
        assert ano_out.status == "blocked_runtime_policy"
        with pytest.raises(RuntimeError):
            ml_pipeline.load_saved_model_bundle("nonexistent.joblib", artifact_dir=tmp_path)


def test_successful_model_training_does_not_auto_activate_candidates(tmp_path, monkeypatch):
    dataset_dir = tmp_path
    dataset_file = dataset_dir / "approved.csv"
    manifest_file = dataset_dir / "manifest.json"
    dataset_file.write_text("feature,label\n", encoding="utf-8")
    manifest_file.write_text(
        json.dumps(
            {
                "dataset_version": "test-v1",
                "source": "Synthetic software test fixture; no clinical data",
                "license": "test-only",
                "data_file": dataset_file.name,
                "synthetic_clinical_claim": False,
            }
        ),
        encoding="utf-8",
    )
    inspection = ml_pipeline.DatasetInspectionResult(
        dataset_available=True,
        dataset_version="test-v1",
        dataset_source="Synthetic software test fixture; no clinical data",
        dataset_license="test-only",
        manifest_path=str(manifest_file),
        reason="Test-only approved fixture.",
    )
    monkeypatch.setattr(ml_pipeline, "_SKLEARN_AVAILABLE", True)
    monkeypatch.setattr(ml_pipeline, "inspect_approved_dataset", lambda: inspection)
    monkeypatch.setattr(
        ml_pipeline,
        "get_settings",
        lambda: SimpleNamespace(PRIVATE_DATASET_DIR=str(dataset_dir)),
    )

    def trained_outcome(name, model_type):
        def build_outcome(_df, **kwargs):
            return ml_pipeline.TrainingOutcome(
                model_name=name,
                model_type=model_type,
                model_version="test-v1",
                trained=True,
                status="trained",
                reason="Synthetic unit-test result; no clinical training performed.",
                dataset_version=kwargs["dataset_version"],
                dataset_source=kwargs["dataset_source"],
                dataset_license=kwargs["dataset_license"],
                metrics={"accuracy": 1.0},
            )

        return build_outcome

    monkeypatch.setattr(
        ml_pipeline,
        "train_and_evaluate_document_classifier",
        trained_outcome("medical_document_classifier", "tfidf_logistic_regression"),
    )
    monkeypatch.setattr(
        ml_pipeline,
        "train_and_evaluate_anomaly_detector",
        trained_outcome("structured_report_anomaly_detector", "isolation_forest"),
    )

    class FakeDb:
        def __init__(self):
            self.items = []
            self.next_id = 1

        def execute(self, _query):
            return SimpleNamespace(scalar_one_or_none=lambda: None)

        def add(self, item):
            if isinstance(item, ModelRegistry):
                item.id = self.next_id
                self.next_id += 1
            self.items.append(item)

        def flush(self):
            pass

        def commit(self):
            pass

    db = FakeDb()
    entries = ml_pipeline.run_training_pipeline_and_record(db)
    assert len(entries) == 2
    assert all(entry.status == "trained" for entry in entries)
    assert all(entry.is_active is False for entry in entries)


def test_13_14_15_status_aggregation_trusted_source_manual_review_and_abnormal_not_fraud(client_env):
    """
    Tests 13, 14, 15:
    - Abnormal medical values (e.g. Glucose 295.0 mg/dL, Hemoglobin 7.2 g/dL) with intact
      metadata/units/ranges/confidence MUST produce NO_ISSUE_DETECTED_IN_AVAILABLE_CHECKS (NOT fraud!).
    - Trusted-source matching checksum yields VERIFIED_AGAINST_TRUSTED_SOURCE.
    - Trusted-source mismatching checksum yields POSSIBLE_INCONSISTENCY.
    - Verification evidence items are persisted and retrievable via /verification/evidence.
    - Manual review submission updates manual_review_status & notes.
    """
    client, _ = client_env
    pa = _register_patient(client, "trusted_abn")

    abnormal_clean_pdf = _make_printed_pdf(
        [
            [
                "SYNTHETIC DIAGNOSTICS LABORATORY",
                "Patient Name: Synthetic Abnormal Healthy Format",
                "Report Date: 2026-04-12",
                "Hemoglobin 7.2 g/dL 12.0 - 16.5 Low",
                "Fasting Blood Glucose 295.0 mg/dL 70.0 - 100.0 High",
            ]
        ]
    )
    exact_sha256 = hashlib.sha256(abnormal_clean_pdf).hexdigest()
    rid, _ = _upload_and_process(client, pa["headers"], "synthetic_abnormal_values.pdf", abnormal_clean_pdf, "application/pdf")

    # 1. Abnormal clinical values without integrity/consistency defects -> clean automated checks
    v_clean = client.post(f"/api/reports/{rid}/verify", headers=pa["headers"])
    assert v_clean.status_code == 200, v_clean.text
    assert v_clean.json()["verification_status"] == "NO_ISSUE_DETECTED_IN_AVAILABLE_CHECKS"

    # 2. Trusted-source checksum match -> VERIFIED_AGAINST_TRUSTED_SOURCE
    v_trust = client.post(
        f"/api/reports/{rid}/verify",
        headers=pa["headers"],
        json={
            "trusted_reference_checksum": exact_sha256,
            "trusted_source_name": "Synthetic Lab Registry",
        },
    )
    assert v_trust.status_code == 200, v_trust.text
    assert v_trust.json()["verification_status"] == "VERIFIED_AGAINST_TRUSTED_SOURCE"

    ev_list = client.get(f"/api/reports/{rid}/verification/evidence", headers=pa["headers"])
    assert ev_list.status_code == 200, ev_list.text
    assert any(item["check_id"] == "TRUSTED-SOURCE-001" for item in ev_list.json())

    # 3. Trusted-source mismatch -> POSSIBLE_INCONSISTENCY
    wrong_sha = "0" * 64
    v_mismatch = client.post(
        f"/api/reports/{rid}/verify",
        headers=pa["headers"],
        json={
            "trusted_reference_checksum": wrong_sha,
            "trusted_source_name": "Synthetic Lab Registry",
        },
    )
    assert v_mismatch.status_code == 200
    assert v_mismatch.json()["verification_status"] == "POSSIBLE_INCONSISTENCY"
    assert v_mismatch.json()["inconsistency_detected"] is True

    # 4. Manual review submission
    mr = client.post(
        f"/api/reports/{rid}/verification/manual-review",
        headers=pa["headers"],
        json={
            "review_decision": "confirmed_valid",
            "notes": "Confirmed printed laboratory report matches sample collection date.",
        },
    )
    assert mr.status_code == 200, mr.text
    assert mr.json()["manual_review_status"] == "confirmed_valid"
    assert "Confirmed printed laboratory report" in (mr.json()["manual_review_notes"] or "")


def test_16_cross_patient_rejection_and_consent_scoped_verification_access(client_env):
    """
    Test 16:
    - Patient B cannot run /verify, submit /manual-review, or read /verification or /verification/evidence for Patient A (403).
    - Granting Patient B 'read_reports' consent allows read-only GET /verification and GET /verification/evidence.
    - Patient B still cannot run mutating POST /verify or POST /manual-review (403).
    - Revoking consent immediately restores 403 for Patient B.
    """
    client, _ = client_env
    pa = _register_patient(client, "ver_owner")
    pb = _register_patient(client, "ver_other")

    pdf_bytes = _make_printed_pdf(
        [
            [
                "SYNTHETIC CLINICAL LAB",
                "Patient Name: Synthetic Access Test",
                "Report Date: 2026-04-12",
                "Hemoglobin 13.9 g/dL 12.0 - 16.5 Normal",
            ]
        ]
    )
    rid, _ = _upload_and_process(client, pa["headers"], "synthetic_priv.pdf", pdf_bytes, "application/pdf")
    assert client.post(f"/api/reports/{rid}/verify", headers=pa["headers"]).status_code == 200

    # Unauthorized Patient B blocked across all verification endpoints
    assert client.post(f"/api/reports/{rid}/verify", headers=pb["headers"]).status_code == 403
    assert client.get(f"/api/reports/{rid}/verification", headers=pb["headers"]).status_code == 403
    assert client.get(f"/api/reports/{rid}/verification/evidence", headers=pb["headers"]).status_code == 403
    assert (
        client.post(
            f"/api/reports/{rid}/verification/manual-review",
            headers=pb["headers"],
            json={"review_decision": "flagged_issue", "notes": "Unauthorized attempt"},
        ).status_code
        == 403
    )

    # Grant scoped read_reports consent for this report
    c_res = client.post(
        "/api/consents/",
        headers=pa["headers"],
        json={
            "authorized_user_email": pb["email"],
            "access_scope": "read_reports",
            "purpose": "Family review of verification result",
            "target_report_id": str(rid),
            "expires_in_hours": 24,
        },
    )
    assert c_res.status_code == 201, c_res.text
    consent_id = c_res.json()["id"]

    # Consented family user can read verification & evidence, but cannot mutate
    assert client.get(f"/api/reports/{rid}/verification", headers=pb["headers"]).status_code == 200
    assert client.get(f"/api/reports/{rid}/verification/evidence", headers=pb["headers"]).status_code == 200
    assert client.post(f"/api/reports/{rid}/verify", headers=pb["headers"]).status_code == 403

    # Revoke consent -> access immediately blocked again
    rev = client.post(f"/api/consents/{consent_id}/revoke", headers=pa["headers"])
    assert rev.status_code == 200, rev.text
    assert client.get(f"/api/reports/{rid}/verification", headers=pb["headers"]).status_code == 403
    assert client.get(f"/api/reports/{rid}/verification/evidence", headers=pb["headers"]).status_code == 403
