from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai.ml_pipeline import (
    _SKLEARN_AVAILABLE,
    inspect_approved_dataset,
    run_training_pipeline_and_record,
)
from app.core.security import get_current_user
from app.database.connection import get_db
from app.models.user import User
from app.models.verification import ModelEvaluation, ModelRegistry
from app.schemas.verification import (
    ModelEvaluationItem,
    ModelEvaluationListResponse,
    ModelStatusItem,
    ModelStatusListResponse,
)

router = APIRouter(prefix="/api/models", tags=["ML Models & Evaluation Status"])


@router.get("/status", response_model=ModelStatusListResponse)
def get_models_status(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ModelStatusListResponse:
    """
    Report ML model training status, dataset provenance, and runtime availability.
    Never exposes patient data, storage paths, or internal secrets.
    """
    entries = list(
        db.execute(select(ModelRegistry).order_by(ModelRegistry.created_at.desc())).scalars().all()
    )
    if not entries:
        entries = run_training_pipeline_and_record(db)

    ds = inspect_approved_dataset()
    return ModelStatusListResponse(
        sklearn_runtime_available=_SKLEARN_AVAILABLE,
        dataset_available=ds.dataset_available,
        dataset_status_reason=ds.reason,
        models=[ModelStatusItem.model_validate(e) for e in entries],
    )


@router.get("/evaluation", response_model=ModelEvaluationListResponse)
def get_models_evaluation(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ModelEvaluationListResponse:
    """Return recorded ML evaluation metrics without exposing patient data."""
    evals = list(
        db.execute(select(ModelEvaluation).order_by(ModelEvaluation.evaluated_at.desc()))
        .scalars()
        .all()
    )
    return ModelEvaluationListResponse(
        evaluations=[ModelEvaluationItem.model_validate(ev) for ev in evals]
    )


@router.get("/datasets")
def list_backend_datasets(
    current_user: User = Depends(get_current_user),
) -> dict:
    """
    List approved CSV dataset metadata in backend/private_datasets/ (no raw patient rows
    and no public download URLs).
    """
    import json
    from pathlib import Path

    ds_dir = Path(__file__).resolve().parents[2] / "private_datasets"
    ds_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = ds_dir / "manifest.json"
    manifest = None
    if manifest_path.exists():
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except Exception:
            manifest = None

    files = [
        {"filename": p.name, "size_bytes": p.stat().st_size}
        for p in sorted(ds_dir.glob("*.csv"))
    ]
    return {
        "dataset_count": len(files),
        "manifest_present": manifest is not None,
        "manifest_summary": (
            {
                "dataset_version": manifest.get("dataset_version"),
                "source": manifest.get("source"),
                "license": manifest.get("license"),
            }
            if isinstance(manifest, dict)
            else None
        ),
        "datasets": files,
    }


@router.get("/registry")
def list_saved_model_registry(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    """
    Return metadata for versioned model artifacts saved under backend/models/ alongside
    PostgreSQL model_registry entries. Never exposes artifact files directly.
    """
    import json
    from pathlib import Path

    models_dir = Path(__file__).resolve().parents[2] / "models"
    models_dir.mkdir(parents=True, exist_ok=True)

    disk_models = []
    for meta_file in sorted(models_dir.glob("*.meta.json")):
        try:
            disk_models.append(json.loads(meta_file.read_text(encoding="utf-8")))
        except Exception:
            continue

    db_entries = list(
        db.execute(select(ModelRegistry).order_by(ModelRegistry.created_at.desc())).scalars().all()
    )
    return {
        "saved_artifacts_count": len(disk_models),
        "saved_artifacts": disk_models,
        "db_registry": [ModelStatusItem.model_validate(e).model_dump() for e in db_entries],
    }

