"""
MedGuard AI — Backend-Only ML Dataset Inspection, Validation, Training & Evaluation CLI.

Reuses the existing backend ML architecture (`app.ai.ml_pipeline`) and never touches
the React frontend or production patient records.

Usage (run from `backend/`):
  .\\.venv\\Scripts\\python.exe scripts\\train_ml.py --inspect
  .\\.venv\\Scripts\\python.exe scripts\\train_ml.py --train --dataset <file.csv> --target <col> --task classification --algorithm random_forest [--group-col patient_id]
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

import numpy as np
import pandas as pd

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.ai.ml_pipeline import _SKLEARN_AVAILABLE, _SKLEARN_BLOCK_REASON

DATASETS_DIR = BACKEND_DIR / "private_datasets"
MODELS_DIR = BACKEND_DIR / "models"

_SENSITIVE_COL_HINTS = ("name", "email", "phone", "mobile", "address", "aadhaar", "ssn", "mrn", "dob", "birth")
_ID_COL_HINTS = ("patient_id", "report_id", "record_id", "user_id", "id")


def inspect_csv_file(csv_path: Path) -> dict[str, Any]:
    df = pd.read_csv(csv_path)
    num_cols = [c for c in df.columns if pd.api.types.is_numeric_dtype(df[c])]
    cat_cols = [c for c in df.columns if c not in num_cols]
    missing = {c: int(df[c].isna().sum()) for c in df.columns}
    dupes = int(df.duplicated().sum())

    outliers: dict[str, int] = {}
    for c in num_cols:
        series = df[c].dropna()
        if len(series) >= 4:
            q1, q3 = float(series.quantile(0.25)), float(series.quantile(0.75))
            iqr = q3 - q1
            if iqr > 0:
                outliers[c] = int(((series < q1 - 1.5 * iqr) | (series > q3 + 1.5 * iqr)).sum())

    sensitive_cols = [
        c for c in df.columns if any(h in c.lower() for h in _SENSITIVE_COL_HINTS)
    ]
    id_cols = [
        c for c in df.columns if c.lower() in _ID_COL_HINTS or c.lower().endswith("_id")
    ]
    demo_hint = any("demo" in c.lower() for c in df.columns)

    class_dist: dict[str, dict[str, int]] = {}
    for c in cat_cols:
        if 1 < df[c].nunique(dropna=True) <= 20:
            class_dist[c] = {str(k): int(v) for k, v in df[c].value_counts(dropna=False).items()}

    blockers: list[str] = []
    if len(df) < 50:
        blockers.append(f"Insufficient rows ({len(df)} < 50 minimum for statistically meaningful evaluation).")
    if demo_hint:
        blockers.append("Dataset contains '_demo' columns indicating non-clinical demo data.")
    if sensitive_cols:
        blockers.append(f"Potential sensitive/PII columns detected: {sensitive_cols}")

    return {
        "filename": csv_path.name,
        "rows": int(df.shape[0]),
        "columns_count": int(df.shape[1]),
        "columns": list(df.columns),
        "dtypes": df.dtypes.astype(str).to_dict(),
        "numerical_columns": num_cols,
        "categorical_columns": cat_cols,
        "missing_values": missing,
        "duplicate_rows": dupes,
        "outlier_counts_iqr": outliers,
        "potential_sensitive_columns": sensitive_cols,
        "identifier_columns": id_cols,
        "candidate_class_distributions": class_dist,
        "eligible_for_training": len(blockers) == 0,
        "blockers": blockers,
    }


def _file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def train_model_from_csv(
    *,
    dataset_name: str,
    target_col: Optional[str],
    task: str,
    algorithm: str,
    group_col: Optional[str],
    version: Optional[str],
) -> dict[str, Any]:
    if not _SKLEARN_AVAILABLE:
        raise RuntimeError(f"scikit-learn unavailable: {_SKLEARN_BLOCK_REASON}")

    import joblib
    from sklearn.compose import ColumnTransformer
    from sklearn.ensemble import IsolationForest, RandomForestClassifier
    from sklearn.impute import SimpleImputer
    from sklearn.linear_model import LogisticRegression
    from sklearn.metrics import (
        accuracy_score,
        average_precision_score,
        confusion_matrix,
        precision_recall_fscore_support,
        roc_auc_score,
    )
    from sklearn.model_selection import GroupShuffleSplit, train_test_split
    from sklearn.pipeline import Pipeline
    from sklearn.preprocessing import OneHotEncoder, StandardScaler
    from sklearn.tree import DecisionTreeClassifier

    csv_path = (DATASETS_DIR / dataset_name).resolve()
    if csv_path.parent != DATASETS_DIR.resolve() or not csv_path.exists():
        raise FileNotFoundError(f"Dataset '{dataset_name}' not found inside {DATASETS_DIR}.")

    audit = inspect_csv_file(csv_path)
    if not audit["eligible_for_training"]:
        return {
            "trained": False,
            "status": "blocked_unsuitable_dataset",
            "reasons": audit["blockers"],
            "audit": audit,
        }

    manifest_path = DATASETS_DIR / "manifest.json"
    if not manifest_path.exists():
        return {
            "trained": False,
            "status": "blocked_missing_manifest",
            "reasons": ["A dataset provenance manifest is required before training."],
        }

    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return {
            "trained": False,
            "status": "blocked_invalid_manifest",
            "reasons": [f"Dataset provenance manifest could not be read ({type(exc).__name__})."],
        }

    if not isinstance(manifest, dict):
        return {
            "trained": False,
            "status": "blocked_invalid_manifest",
            "reasons": ["Dataset provenance manifest must be a JSON object."],
        }
    if manifest.get("synthetic_clinical_claim") is True:
        return {
            "trained": False,
            "status": "blocked_synthetic_clinical_claim",
            "reasons": ["Manifest marks synthetic_clinical_claim=true."],
        }

    provenance_fields = ("source", "license", "dataset_version")
    if (
        manifest.get("data_file") != csv_path.name
        or manifest.get("synthetic_clinical_claim") is not False
        or any(
            not isinstance(manifest.get(field), str) or not manifest[field].strip()
            for field in provenance_fields
        )
    ):
        return {
            "trained": False,
            "status": "blocked_invalid_manifest",
            "reasons": [
                "Manifest must name the selected data file and provide source, license, dataset_version, "
                "and synthetic_clinical_claim=false."
            ],
        }

    provenance = {
        "source": manifest["source"].strip(),
        "license": manifest["license"].strip(),
        "dataset_version": manifest["dataset_version"].strip(),
    }

    df = pd.read_csv(csv_path).drop_duplicates().reset_index(drop=True)
    excluded = set(audit["potential_sensitive_columns"]) | set(audit["identifier_columns"])
    if group_col:
        excluded.add(group_col)

    MODELS_DIR.mkdir(parents=True, exist_ok=True)
    model_version = version or datetime.now(timezone.utc).strftime("v%Y%m%d%H%M%S")
    dataset_sha = _file_sha256(csv_path)

    if task == "anomaly_detection":
        feature_cols = [c for c in audit["numerical_columns"] if c not in excluded]
        if not feature_cols:
            raise ValueError("No eligible numerical feature columns available for anomaly detection.")
        X = df[feature_cols]
        pipe = Pipeline([
            ("imputer", SimpleImputer(strategy="median")),
            ("scaler", StandardScaler()),
            ("model", IsolationForest(n_estimators=150, contamination="auto", random_state=42)),
        ])
        pipe.fit(X)
        scores = pipe.named_steps["model"].decision_function(pipe.named_steps["scaler"].transform(pipe.named_steps["imputer"].transform(X)))
        preds = pipe.predict(X)
        artifact_name = f"isolation_forest_{model_version}.joblib"
        joblib.dump({"pipeline": pipe, "features": feature_cols, "task": task}, MODELS_DIR / artifact_name)
        meta = {
            "model_name": f"medguard_anomaly_{model_version}",
            "algorithm": "isolation_forest",
            "task": task,
            "version": model_version,
            "status": "experimental",
            "is_active": False,
            "dataset_filename": csv_path.name,
            "dataset_sha256": dataset_sha,
            "provenance": provenance,
            "features": feature_cols,
            "target": None,
            "metrics": {
                "rows_fitted": int(len(X)),
                "flagged_outliers_count": int((preds == -1).sum()),
                "score_mean": round(float(np.mean(scores)), 5),
                "score_std": round(float(np.std(scores)), 5),
            },
            "trained_at": datetime.now(timezone.utc).isoformat(),
            "artifact_file": artifact_name,
        }
        (MODELS_DIR / f"isolation_forest_{model_version}.meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
        return {"trained": True, **meta}

    if task != "classification":
        raise ValueError(f"Unsupported task '{task}'. Choose 'classification' or 'anomaly_detection'.")
    if not target_col or target_col not in df.columns:
        raise ValueError(f"Valid --target column is required (available: {list(df.columns)}).")

    df = df.dropna(subset=[target_col]).reset_index(drop=True)
    y = df[target_col].astype(str)
    if y.nunique() < 2:
        return {
            "trained": False,
            "status": "blocked_single_class_target",
            "reasons": ["Target column must have at least 2 distinct classes."],
        }

    feature_cols = [c for c in df.columns if c != target_col and c not in excluded]
    if not feature_cols:
        raise ValueError("No eligible feature columns remain after removing target/identifier/sensitive columns.")

    num_feats = [c for c in feature_cols if pd.api.types.is_numeric_dtype(df[c])]
    cat_feats = [c for c in feature_cols if c not in num_feats]

    transformers = []
    if num_feats:
        transformers.append(("num", Pipeline([("imp", SimpleImputer(strategy="median")), ("sc", StandardScaler())]), num_feats))
    if cat_feats:
        transformers.append(("cat", Pipeline([("imp", SimpleImputer(strategy="most_frequent")), ("ohe", OneHotEncoder(handle_unknown="ignore"))]), cat_feats))
    pre = ColumnTransformer(transformers)

    alg_map = {
        "random_forest": RandomForestClassifier(n_estimators=200, class_weight="balanced", random_state=42),
        "logistic_regression": LogisticRegression(max_iter=1000, class_weight="balanced", random_state=42),
        "decision_tree": DecisionTreeClassifier(max_depth=8, class_weight="balanced", random_state=42),
    }
    if algorithm not in alg_map:
        raise ValueError(f"Unsupported algorithm '{algorithm}'. Choose from {list(alg_map.keys())}.")

    X = df[feature_cols]
    if group_col and group_col in df.columns and df[group_col].nunique() >= 4:
        gss = GroupShuffleSplit(n_splits=1, test_size=0.25, random_state=42)
        train_idx, test_idx = next(gss.split(X, y, groups=df[group_col]))
        split_strategy = f"GroupShuffleSplit({group_col})"
    else:
        strat = y if y.value_counts().min() >= 2 else None
        train_idx, test_idx = train_test_split(np.arange(len(df)), test_size=0.25, random_state=42, stratify=strat)
        split_strategy = "train_test_split"

    X_train, X_test = X.iloc[train_idx], X.iloc[test_idx]
    y_train, y_test = y.iloc[train_idx], y.iloc[test_idx]

    pipe = Pipeline([("preprocess", pre), ("model", alg_map[algorithm])])
    pipe.fit(X_train, y_train)
    y_pred = pipe.predict(X_test)

    acc = float(accuracy_score(y_test, y_pred))
    prec, rec, f1, _ = precision_recall_fscore_support(y_test, y_pred, average="weighted", zero_division=0)
    labels_sorted = sorted(set(y_train.unique()) | set(y_test.unique()))
    cm = confusion_matrix(y_test, y_pred, labels=labels_sorted).tolist()

    metrics: dict[str, Any] = {
        "split_strategy": split_strategy,
        "train_rows": int(len(X_train)),
        "test_rows": int(len(X_test)),
        "accuracy": round(acc, 4),
        "precision_weighted": round(float(prec), 4),
        "recall_weighted": round(float(rec), 4),
        "f1_weighted": round(float(f1), 4),
        "labels": labels_sorted,
        "confusion_matrix": cm,
    }

    if len(labels_sorted) == 2 and hasattr(pipe, "predict_proba") and len(set(y_test)) == 2:
        probs = pipe.predict_proba(X_test)[:, 1]
        y_bin = (y_test == labels_sorted[1]).astype(int)
        metrics["roc_auc"] = round(float(roc_auc_score(y_bin, probs)), 4)
        metrics["pr_auc"] = round(float(average_precision_score(y_bin, probs)), 4)

    artifact_name = f"{algorithm}_{model_version}.joblib"
    joblib.dump(
        {"pipeline": pipe, "features": feature_cols, "target": target_col, "labels": labels_sorted, "task": task},
        MODELS_DIR / artifact_name,
    )
    meta = {
        "model_name": f"medguard_{algorithm}_{model_version}",
        "algorithm": algorithm,
        "task": task,
        "version": model_version,
        "status": "experimental",
        "is_active": False,
        "dataset_filename": csv_path.name,
        "dataset_sha256": dataset_sha,
        "provenance": provenance,
        "features": feature_cols,
        "target": target_col,
        "metrics": metrics,
        "trained_at": datetime.now(timezone.utc).isoformat(),
        "artifact_file": artifact_name,
    }
    (MODELS_DIR / f"{algorithm}_{model_version}.meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    return {"trained": True, **meta}


def main() -> None:
    parser = argparse.ArgumentParser(description="MedGuard AI Backend ML CLI")
    parser.add_argument("--inspect", action="store_true", help="Inspect all CSVs in backend/private_datasets/")
    parser.add_argument("--train", action="store_true", help="Train a model from an approved CSV dataset")
    parser.add_argument("--dataset", type=str, help="CSV filename inside backend/private_datasets/")
    parser.add_argument("--target", type=str, default=None, help="Target column name for classification")
    parser.add_argument("--task", type=str, default="classification", choices=["classification", "anomaly_detection"])
    parser.add_argument(
        "--algorithm",
        type=str,
        default="random_forest",
        choices=["random_forest", "logistic_regression", "decision_tree", "isolation_forest"],
    )
    parser.add_argument("--group-col", type=str, default=None, help="Optional patient/group column for leak-free split")
    parser.add_argument("--version", type=str, default=None, help="Optional model version tag")
    args = parser.parse_args()

    DATASETS_DIR.mkdir(parents=True, exist_ok=True)
    MODELS_DIR.mkdir(parents=True, exist_ok=True)

    if args.inspect:
        csvs = sorted(DATASETS_DIR.glob("*.csv"))
        report = {
            "datasets_dir": str(DATASETS_DIR),
            "sklearn_available": _SKLEARN_AVAILABLE,
            "csv_count": len(csvs),
            "datasets": [inspect_csv_file(p) for p in csvs],
        }
        print(json.dumps(report, indent=2))
        return

    if args.train:
        if not args.dataset:
            parser.error("--dataset is required when using --train")
        outcome = train_model_from_csv(
            dataset_name=args.dataset,
            target_col=args.target,
            task=args.task,
            algorithm=args.algorithm,
            group_col=args.group_col,
            version=args.version,
        )
        print(json.dumps(outcome, indent=2))
        return

    parser.print_help()


if __name__ == "__main__":
    main()
