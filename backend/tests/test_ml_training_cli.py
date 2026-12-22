import json

import pytest

from scripts import train_ml


@pytest.mark.parametrize(
    ("manifest", "expected_status"),
    [
        (None, "blocked_missing_manifest"),
        (
            {
                "data_file": "approved.csv",
                "source": "Synthetic software test fixture (no clinical records)",
                "dataset_version": "test-v1",
                "synthetic_clinical_claim": False,
            },
            "blocked_invalid_manifest",
        ),
        (
            {
                "data_file": "another.csv",
                "source": "Synthetic software test fixture (no clinical records)",
                "license": "CC0-1.0",
                "dataset_version": "test-v1",
                "synthetic_clinical_claim": False,
            },
            "blocked_invalid_manifest",
        ),
    ],
)
def test_training_cli_blocks_missing_or_incomplete_provenance(
    tmp_path, monkeypatch, manifest, expected_status
):
    if not train_ml._SKLEARN_AVAILABLE:
        pytest.skip("scikit-learn is unavailable in this environment")

    datasets_dir = tmp_path / "datasets"
    datasets_dir.mkdir()
    (datasets_dir / "approved.csv").write_text("feature,label\n", encoding="utf-8")
    if manifest is not None:
        (datasets_dir / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")

    monkeypatch.setattr(train_ml, "DATASETS_DIR", datasets_dir)
    monkeypatch.setattr(train_ml, "MODELS_DIR", tmp_path / "models")
    monkeypatch.setattr(
        train_ml,
        "inspect_csv_file",
        lambda _: {
            "eligible_for_training": True,
            "blockers": [],
            "potential_sensitive_columns": [],
            "identifier_columns": [],
        },
    )

    outcome = train_ml.train_model_from_csv(
        dataset_name="approved.csv",
        target_col="label",
        task="classification",
        algorithm="random_forest",
        group_col=None,
        version="test-v1",
    )

    assert outcome["trained"] is False
    assert outcome["status"] == expected_status
    assert not (tmp_path / "models").exists()
