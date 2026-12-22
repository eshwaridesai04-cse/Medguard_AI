import hashlib
import json
import os
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

import numpy as np
import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.verification import ModelEvaluation, ModelRegistry

try:
    import joblib
    from sklearn.ensemble import IsolationForest
    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.linear_model import LogisticRegression
    from sklearn.metrics import (
        accuracy_score,
        confusion_matrix,
        precision_recall_fscore_support,
        roc_auc_score,
    )
    from sklearn.model_selection import GroupShuffleSplit

    _SKLEARN_AVAILABLE = True
    _SKLEARN_BLOCK_REASON: Optional[str] = None
except Exception as exc:  # pragma: no cover - triggered on OS policy DLL block
    joblib = None  # type: ignore[assignment]
    TfidfVectorizer = None  # type: ignore[assignment]
    LogisticRegression = None  # type: ignore[assignment]
    IsolationForest = None  # type: ignore[assignment]
    _SKLEARN_AVAILABLE = False
    _SKLEARN_BLOCK_REASON = f"scikit-learn unavailable in runtime environment ({type(exc).__name__}: {exc})"

DOCUMENT_CATEGORIES: tuple[str, ...] = (
    "CBC",
    "Lipid profile",
    "Thyroid profile",
    "Glucose report",
    "Kidney function test",
    "Liver function test",
)

ANOMALY_FEATURE_NAMES: tuple[str, ...] = (
    "measurement_count",
    "missing_unit_ratio",
    "missing_ref_range_ratio",
    "invalid_date_count",
    "duplicate_parameter_count",
    "mean_ocr_confidence",
    "min_ocr_confidence",
)


@dataclass(frozen=True)
class DatasetInspectionResult:
    dataset_available: bool
    dataset_version: str
    dataset_source: str
    dataset_license: str
    manifest_path: Optional[str]
    reason: str


@dataclass
class TrainingOutcome:
    model_name: str
    model_type: str
    model_version: str
    trained: bool
    status: str  # trained | blocked_no_dataset | blocked_runtime_policy
    reason: str
    dataset_version: str
    dataset_source: str
    dataset_license: str
    metrics: dict[str, Any] = field(default_factory=dict)
    artifact_storage_key: Optional[str] = None


def preprocess_medical_text_for_tfidf(text: str) -> str:
    """Clean report text for TF-IDF without leaking PII patterns if invoked on approved data."""
    import re

    cleaned = text.lower()
    cleaned = re.sub(r"\b\d{4}[-/]\d{2}[-/]\d{2}\b", " ", cleaned)
    cleaned = re.sub(r"[^a-z0-9%./\s-]", " ", cleaned)
    return " ".join(cleaned.split())


def inspect_approved_dataset() -> DatasetInspectionResult:
    """
    Inspect PRIVATE_DATASET_DIR for a genuine, legally usable, labelled dataset
    accompanied by a provenance manifest (`manifest.json`).
    Never fabricates labels or reads production patient tables.
    """
    dataset_dir = Path(get_settings().PRIVATE_DATASET_DIR).resolve()
    manifest_path = dataset_dir / "manifest.json"
    if not manifest_path.exists():
        return DatasetInspectionResult(
            dataset_available=False,
            dataset_version="none",
            dataset_source="none",
            dataset_license="none",
            manifest_path=None,
            reason=(
                "No legally usable, labelled dataset manifest found in PRIVATE_DATASET_DIR. "
                "Automatic training on uploaded patient reports is disabled by privacy policy."
            ),
        )

    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        data_file = dataset_dir / str(manifest.get("data_file", ""))
        if not data_file.exists():
            return DatasetInspectionResult(
                dataset_available=False,
                dataset_version=str(manifest.get("dataset_version", "unknown")),
                dataset_source=str(manifest.get("source", "unknown")),
                dataset_license=str(manifest.get("license", "unknown")),
                manifest_path=str(manifest_path),
                reason=f"Manifest found, but referenced dataset file '{data_file.name}' is missing.",
            )
        if not manifest.get("license") or not manifest.get("source"):
            return DatasetInspectionResult(
                dataset_available=False,
                dataset_version=str(manifest.get("dataset_version", "unknown")),
                dataset_source=str(manifest.get("source", "missing")),
                dataset_license=str(manifest.get("license", "missing")),
                manifest_path=str(manifest_path),
                reason="Dataset manifest must declare both source and license.",
            )
        if manifest.get("synthetic_clinical_claim", False):
            return DatasetInspectionResult(
                dataset_available=False,
                dataset_version=str(manifest.get("dataset_version", "rejected")),
                dataset_source=str(manifest.get("source", "rejected")),
                dataset_license=str(manifest.get("license", "rejected")),
                manifest_path=str(manifest_path),
                reason="Rejected: dataset marked as synthetic clinical claim.",
            )
        return DatasetInspectionResult(
            dataset_available=True,
            dataset_version=str(manifest.get("dataset_version", "v1")),
            dataset_source=str(manifest["source"]),
            dataset_license=str(manifest["license"]),
            manifest_path=str(manifest_path),
            reason="Verified dataset manifest and file available.",
        )
    except Exception as exc:
        return DatasetInspectionResult(
            dataset_available=False,
            dataset_version="invalid",
            dataset_source="unknown",
            dataset_license="unknown",
            manifest_path=str(manifest_path),
            reason=f"Invalid dataset manifest ({type(exc).__name__}).",
        )


def build_anomaly_feature_vector(
    *,
    measurement_count: int,
    missing_unit_count: int,
    missing_ref_count: int,
    invalid_date_count: int,
    duplicate_param_count: int,
    ocr_confidences: list[float],
) -> list[float]:
    """
    Build strictly non-PII numeric features for Isolation Forest.
    Never uses patient names, emails, phones, or identifiers.
    """
    total = max(measurement_count, 1)
    mean_conf = float(np.mean(ocr_confidences)) if ocr_confidences else 0.0
    min_conf = float(np.min(ocr_confidences)) if ocr_confidences else 0.0
    return [
        float(measurement_count),
        round(missing_unit_count / total, 4),
        round(missing_ref_count / total, 4),
        float(invalid_date_count),
        float(duplicate_param_count),
        round(mean_conf, 2),
        round(min_conf, 2),
    ]


def train_and_evaluate_document_classifier(
    df: pd.DataFrame,
    *,
    dataset_version: str,
    dataset_source: str,
    dataset_license: str,
    model_version: str = "clf-v1.0.0",
    artifact_dir: Optional[Path] = None,
) -> TrainingOutcome:
    """
    Train TF-IDF + LogisticRegression document category classifier using patient/source-level
    GroupShuffleSplit to prevent leakage and evaluate Accuracy, Precision, Recall, F1,
    Confusion Matrix, and ROC-AUC.
    """
    if not _SKLEARN_AVAILABLE:
        return TrainingOutcome(
            model_name="medical_document_classifier",
            model_type="tfidf_logistic_regression",
            model_version=model_version,
            trained=False,
            status="blocked_runtime_policy",
            reason=_SKLEARN_BLOCK_REASON or "scikit-learn unavailable.",
            dataset_version=dataset_version,
            dataset_source=dataset_source,
            dataset_license=dataset_license,
        )

    required_cols = {"text", "category", "source_group_id"}
    if not required_cols.issubset(df.columns):
        return TrainingOutcome(
            model_name="medical_document_classifier",
            model_type="tfidf_logistic_regression",
            model_version=model_version,
            trained=False,
            status="blocked_invalid_dataset",
            reason=f"Dataset missing required columns: {sorted(required_cols - set(df.columns))}.",
            dataset_version=dataset_version,
            dataset_source=dataset_source,
            dataset_license=dataset_license,
        )

    clean_df = df.dropna(subset=["text", "category", "source_group_id"]).copy()
    clean_df["clean_text"] = clean_df["text"].astype(str).map(preprocess_medical_text_for_tfidf)
    # Deduplicate near-identical text rows before splitting to prevent leakage
    clean_df["text_sig"] = clean_df["clean_text"].map(
        lambda s: hashlib.sha256(s.encode("utf-8")).hexdigest()
    )
    clean_df = clean_df.drop_duplicates(subset=["text_sig"]).reset_index(drop=True)

    if len(clean_df) < 12 or clean_df["source_group_id"].nunique() < 2 or clean_df["category"].nunique() < 2:
        return TrainingOutcome(
            model_name="medical_document_classifier",
            model_type="tfidf_logistic_regression",
            model_version=model_version,
            trained=False,
            status="blocked_insufficient_data",
            reason="Need >= 12 unique samples across >= 2 source groups and >= 2 categories for group-split evaluation.",
            dataset_version=dataset_version,
            dataset_source=dataset_source,
            dataset_license=dataset_license,
        )

    splitter = GroupShuffleSplit(n_splits=1, test_size=0.25, random_state=42)
    train_idx, test_idx = next(
        splitter.split(clean_df["clean_text"], clean_df["category"], groups=clean_df["source_group_id"])
    )
    train_df = clean_df.iloc[train_idx]
    test_df = clean_df.iloc[test_idx]

    vectorizer = TfidfVectorizer(ngram_range=(1, 2), max_features=3000, min_df=1)
    X_train = vectorizer.fit_transform(train_df["clean_text"])
    X_test = vectorizer.transform(test_df["clean_text"])

    clf = LogisticRegression(max_iter=1000, random_state=42)
    clf.fit(X_train, train_df["category"])

    y_true = test_df["category"].tolist()
    y_pred = clf.predict(X_test).tolist()
    y_prob = clf.predict_proba(X_test)

    acc = float(accuracy_score(y_true, y_pred))
    prec, rec, f1, _ = precision_recall_fscore_support(
        y_true, y_pred, average="weighted", zero_division=0
    )
    labels = sorted(set(y_true) | set(y_pred))
    cm = confusion_matrix(y_true, y_pred, labels=labels).tolist()

    roc_auc: Optional[float] = None
    try:
        if len(clf.classes_) == 2 and set(y_true) == set(clf.classes_):
            roc_auc = float(roc_auc_score(y_true, y_prob[:, 1]))
        elif len(clf.classes_) > 2 and set(y_true).issubset(set(clf.classes_)) and len(set(y_true)) == len(clf.classes_):
            roc_auc = float(roc_auc_score(y_true, y_prob, multi_class="ovr", average="weighted"))
    except ValueError:
        roc_auc = None

    metrics = {
        "accuracy": round(acc, 4),
        "precision_weighted": round(float(prec), 4),
        "recall_weighted": round(float(rec), 4),
        "f1_weighted": round(float(f1), 4),
        "roc_auc": round(roc_auc, 4) if roc_auc is not None else None,
        "confusion_matrix": {"labels": labels, "matrix": cm},
        "train_samples": int(len(train_df)),
        "test_samples": int(len(test_df)),
    }

    target_dir = (artifact_dir or Path(get_settings().PRIVATE_MODEL_DIR)).resolve()
    target_dir.mkdir(parents=True, exist_ok=True)
    bundle_key = f"doc_classifier_{model_version}.joblib"
    bundle_path = target_dir / bundle_key
    joblib.dump(
        {
            "model": clf,
            "vectorizer": vectorizer,
            "feature_config": {"ngram_range": [1, 2], "max_features": 3000},
            "training_config": {"algorithm": "LogisticRegression", "max_iter": 1000, "split": "GroupShuffleSplit"},
            "dataset_version": dataset_version,
            "model_version": model_version,
            "metrics": metrics,
        },
        bundle_path,
    )

    return TrainingOutcome(
        model_name="medical_document_classifier",
        model_type="tfidf_logistic_regression",
        model_version=model_version,
        trained=True,
        status="trained",
        reason="Model trained and evaluated with group-separated split.",
        dataset_version=dataset_version,
        dataset_source=dataset_source,
        dataset_license=dataset_license,
        metrics=metrics,
        artifact_storage_key=bundle_key,
    )


def train_and_evaluate_anomaly_detector(
    df: pd.DataFrame,
    *,
    dataset_version: str,
    dataset_source: str,
    dataset_license: str,
    model_version: str = "iforest-v1.0.0",
    artifact_dir: Optional[Path] = None,
) -> TrainingOutcome:
    """
    Train experimental Isolation Forest anomaly detector on non-PII structured features
    and evaluate Precision, Recall, and False Positive Rate against independently
    labelled evaluation examples (1 = anomaly, 0 = normal).
    """
    if not _SKLEARN_AVAILABLE:
        return TrainingOutcome(
            model_name="structured_report_anomaly_detector",
            model_type="isolation_forest",
            model_version=model_version,
            trained=False,
            status="blocked_runtime_policy",
            reason=_SKLEARN_BLOCK_REASON or "scikit-learn unavailable.",
            dataset_version=dataset_version,
            dataset_source=dataset_source,
            dataset_license=dataset_license,
        )

    required = set(ANOMALY_FEATURE_NAMES) | {"is_anomaly_label", "source_group_id"}
    if not required.issubset(df.columns):
        return TrainingOutcome(
            model_name="structured_report_anomaly_detector",
            model_type="isolation_forest",
            model_version=model_version,
            trained=False,
            status="blocked_invalid_dataset",
            reason=f"Dataset missing required columns: {sorted(required - set(df.columns))}.",
            dataset_version=dataset_version,
            dataset_source=dataset_source,
            dataset_license=dataset_license,
        )

    clean_df = df.dropna(subset=list(required)).reset_index(drop=True)
    if len(clean_df) < 12 or clean_df["source_group_id"].nunique() < 2:
        return TrainingOutcome(
            model_name="structured_report_anomaly_detector",
            model_type="isolation_forest",
            model_version=model_version,
            trained=False,
            status="blocked_insufficient_data",
            reason="Need >= 12 labelled non-PII feature rows across >= 2 source groups.",
            dataset_version=dataset_version,
            dataset_source=dataset_source,
            dataset_license=dataset_license,
        )

    splitter = GroupShuffleSplit(n_splits=1, test_size=0.3, random_state=42)
    train_idx, test_idx = next(
        splitter.split(clean_df[list(ANOMALY_FEATURE_NAMES)], clean_df["is_anomaly_label"], groups=clean_df["source_group_id"])
    )
    train_df = clean_df.iloc[train_idx]
    test_df = clean_df.iloc[test_idx]

    # Fit Isolation Forest strictly on normal (label == 0) training examples
    train_normal = train_df[train_df["is_anomaly_label"] == 0][list(ANOMALY_FEATURE_NAMES)]
    if len(train_normal) < 5:
        return TrainingOutcome(
            model_name="structured_report_anomaly_detector",
            model_type="isolation_forest",
            model_version=model_version,
            trained=False,
            status="blocked_insufficient_data",
            reason="Insufficient normal training examples for Isolation Forest baseline.",
            dataset_version=dataset_version,
            dataset_source=dataset_source,
            dataset_license=dataset_license,
        )

    model = IsolationForest(contamination=0.08, random_state=42)
    model.fit(train_normal)

    X_test = test_df[list(ANOMALY_FEATURE_NAMES)]
    y_true = test_df["is_anomaly_label"].astype(int).to_numpy()
    raw_preds = model.predict(X_test)  # -1 = anomaly, 1 = normal
    y_pred = np.where(raw_preds == -1, 1, 0)

    tp = int(np.sum((y_true == 1) & (y_pred == 1)))
    fp = int(np.sum((y_true == 0) & (y_pred == 1)))
    tn = int(np.sum((y_true == 0) & (y_pred == 0)))
    fn = int(np.sum((y_true == 1) & (y_pred == 0)))

    precision = round(tp / float(tp + fp), 4) if (tp + fp) > 0 else 0.0
    recall = round(tp / float(tp + fn), 4) if (tp + fn) > 0 else 0.0
    fpr = round(fp / float(fp + tn), 4) if (fp + tn) > 0 else 0.0

    metrics = {
        "precision": precision,
        "recall": recall,
        "false_positive_rate": fpr,
        "tp": tp,
        "fp": fp,
        "tn": tn,
        "fn": fn,
        "train_normal_samples": int(len(train_normal)),
        "test_samples": int(len(test_df)),
    }

    target_dir = (artifact_dir or Path(get_settings().PRIVATE_MODEL_DIR)).resolve()
    target_dir.mkdir(parents=True, exist_ok=True)
    bundle_key = f"anomaly_iforest_{model_version}.joblib"
    joblib.dump(
        {
            "model": model,
            "feature_config": {"features": list(ANOMALY_FEATURE_NAMES)},
            "training_config": {"algorithm": "IsolationForest", "contamination": 0.08, "split": "GroupShuffleSplit"},
            "dataset_version": dataset_version,
            "model_version": model_version,
            "metrics": metrics,
        },
        target_dir / bundle_key,
    )

    return TrainingOutcome(
        model_name="structured_report_anomaly_detector",
        model_type="isolation_forest",
        model_version=model_version,
        trained=True,
        status="trained",
        reason="Isolation Forest trained on non-PII features and evaluated against held-out labels.",
        dataset_version=dataset_version,
        dataset_source=dataset_source,
        dataset_license=dataset_license,
        metrics=metrics,
        artifact_storage_key=bundle_key,
    )


def load_saved_model_bundle(artifact_storage_key: str, artifact_dir: Optional[Path] = None) -> dict[str, Any]:
    """Load a persisted joblib model artifact safely from PRIVATE_MODEL_DIR."""
    if not _SKLEARN_AVAILABLE:
        raise RuntimeError(_SKLEARN_BLOCK_REASON or "scikit-learn runtime unavailable.")
    safe_key = Path(artifact_storage_key).name
    target_dir = (artifact_dir or Path(get_settings().PRIVATE_MODEL_DIR)).resolve()
    bundle_path = (target_dir / safe_key).resolve()
    if bundle_path.parent != target_dir or not bundle_path.exists():
        raise FileNotFoundError(f"Model artifact '{safe_key}' not found.")
    return joblib.load(bundle_path)


def run_training_pipeline_and_record(db: Session) -> list[ModelRegistry]:
    """
    Inspect approved dataset provenance and run training if and only if both
    a legally usable dataset and scikit-learn runtime are available.
    Otherwise persists honest 'untrained'/'blocked' status in model_registry.
    """
    ds = inspect_approved_dataset()
    entries: list[ModelRegistry] = []

    if not _SKLEARN_AVAILABLE or not ds.dataset_available:
        reason = _SKLEARN_BLOCK_REASON if not _SKLEARN_AVAILABLE else ds.reason
        if not _SKLEARN_AVAILABLE and not ds.dataset_available:
            reason = f"{ds.reason} Additionally: {_SKLEARN_BLOCK_REASON}"

        specs = [
            (
                "medical_document_classifier",
                "tfidf_logistic_regression",
                "clf-untrained",
                {"vectorizer": "TF-IDF", "categories": list(DOCUMENT_CATEGORIES)},
                {"algorithm": "LogisticRegression", "status": "not_trained"},
            ),
            (
                "structured_report_anomaly_detector",
                "isolation_forest",
                "iforest-untrained",
                {"features": list(ANOMALY_FEATURE_NAMES), "pii_excluded": True},
                {"algorithm": "IsolationForest", "status": "not_trained"},
            ),
        ]
        for m_name, m_type, m_ver, f_cfg, t_cfg in specs:
            existing = db.execute(
                select(ModelRegistry).where(ModelRegistry.model_name == m_name)
            ).scalar_one_or_none()
            if existing is None:
                entry = ModelRegistry(
                    model_name=m_name,
                    model_type=m_type,
                    model_version=m_ver,
                    dataset_version=ds.dataset_version,
                    dataset_source=ds.dataset_source,
                    dataset_license=ds.dataset_license,
                    artifact_storage_key=None,
                    feature_config_json=f_cfg,
                    training_config_json=t_cfg,
                    status="blocked",
                    status_reason=reason,
                    is_active=False,
                )
                db.add(entry)
                entries.append(entry)
            else:
                existing.status = "blocked"
                existing.status_reason = reason
                existing.is_active = False
                entries.append(existing)
        db.commit()
        return entries

    # If a genuine dataset manifest exists AND sklearn loads, execute real training
    manifest = json.loads(Path(ds.manifest_path).read_text(encoding="utf-8"))
    data_path = Path(get_settings().PRIVATE_DATASET_DIR).resolve() / manifest["data_file"]
    df = pd.read_csv(data_path)

    clf_outcome = train_and_evaluate_document_classifier(
        df,
        dataset_version=ds.dataset_version,
        dataset_source=ds.dataset_source,
        dataset_license=ds.dataset_license,
    )
    iforest_outcome = train_and_evaluate_anomaly_detector(
        df,
        dataset_version=ds.dataset_version,
        dataset_source=ds.dataset_source,
        dataset_license=ds.dataset_license,
    )
    for out in (clf_outcome, iforest_outcome):
        entry = ModelRegistry(
            model_name=out.model_name,
            model_type=out.model_type,
            model_version=out.model_version,
            dataset_version=out.dataset_version,
            dataset_source=out.dataset_source,
            dataset_license=out.dataset_license,
            artifact_storage_key=out.artifact_storage_key,
            feature_config_json={"features": list(ANOMALY_FEATURE_NAMES)} if "anomaly" in out.model_name else {"vectorizer": "TF-IDF"},
            training_config_json={"dataset_version": out.dataset_version},
            status=out.status,
            status_reason=out.reason,
            is_active=False,
        )
        db.add(entry)
        db.flush()
        if out.trained and out.metrics:
            db.add(
                ModelEvaluation(
                    model_registry_id=entry.id,
                    evaluation_dataset_version=out.dataset_version,
                    split_strategy="GroupShuffleSplit (source/patient isolated)",
                    metrics_json=out.metrics,
                    notes=out.reason,
                )
            )
        entries.append(entry)
    db.commit()
    return entries


def run_advisory_ml_inference(
    db: Session,
    *,
    report_text: str,
    anomaly_features: list[float],
) -> dict[str, Any]:
    """
    Run trained ML models if and only if active trained artifacts exist in ModelRegistry.
    Never invents predictions or claims untrained models are active.
    """
    clf_entry = db.execute(
        select(ModelRegistry).where(
            ModelRegistry.model_name == "medical_document_classifier",
            ModelRegistry.is_active.is_(True),
            ModelRegistry.status == "trained",
        )
    ).scalar_one_or_none()

    anomaly_entry = db.execute(
        select(ModelRegistry).where(
            ModelRegistry.model_name == "structured_report_anomaly_detector",
            ModelRegistry.is_active.is_(True),
            ModelRegistry.status == "trained",
        )
    ).scalar_one_or_none()

    result: dict[str, Any] = {
        "classification": {"status": "not_trained", "predicted_category": None, "confidence": None, "model_version": None},
        "anomaly_detection": {"status": "not_trained", "is_anomaly": None, "score": None, "model_version": None},
    }

    if clf_entry and clf_entry.artifact_storage_key and _SKLEARN_AVAILABLE:
        try:
            bundle = load_saved_model_bundle(clf_entry.artifact_storage_key)
            cleaned = preprocess_medical_text_for_tfidf(report_text)
            vec = bundle["vectorizer"].transform([cleaned])
            probs = bundle["model"].predict_proba(vec)[0]
            best_idx = int(np.argmax(probs))
            result["classification"] = {
                "status": "evaluated",
                "predicted_category": str(bundle["model"].classes_[best_idx]),
                "confidence": round(float(probs[best_idx]), 4),
                "model_version": clf_entry.model_version,
            }
        except Exception as exc:
            result["classification"]["status"] = f"error ({type(exc).__name__})"

    if anomaly_entry and anomaly_entry.artifact_storage_key and _SKLEARN_AVAILABLE:
        try:
            bundle = load_saved_model_bundle(anomaly_entry.artifact_storage_key)
            arr = np.array([anomaly_features], dtype=float)
            pred = int(bundle["model"].predict(arr)[0])
            score = float(bundle["model"].decision_function(arr)[0])
            result["anomaly_detection"] = {
                "status": "evaluated_advisory_only",
                "is_anomaly": bool(pred == -1),
                "score": round(score, 4),
                "model_version": anomaly_entry.model_version,
            }
        except Exception as exc:
            result["anomaly_detection"]["status"] = f"error ({type(exc).__name__})"

    return result
