from pathlib import Path
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import get_active_db_backend, get_db
from app.demo.synthetic_generator import ensure_synthetic_assets_and_trusted_records
from app.models.user import User
from app.ocr.extractor import is_tesseract_available, resolve_tesseract_binary
from app.security.auth import get_current_user

router = APIRouter(prefix="/api", tags=["System & Synthetic Samples"])


@router.get("/health")
def system_health(db: Session = Depends(get_db)):
    tesseract_path = resolve_tesseract_binary()
    return {
        "status": "ok",
        "app_name": "MUDGUARD AI",
        "database_backend": get_active_db_backend(),
        "tesseract_available": is_tesseract_available(),
        "tesseract_path": tesseract_path,
        "opencv_enabled": True,
        "encryption": "AES-256-GCM",
        "password_hashing": "Argon2id",
    }


@router.get("/demo/synthetic-samples")
def list_synthetic_samples(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    catalog = ensure_synthetic_assets_and_trusted_records(db)
    return {
        "notice": "All files below are synthetic demonstration reports—never real patient data.",
        "samples": catalog,
    }


@router.get("/demo/synthetic-samples/{filename}")
def download_synthetic_sample(
    filename: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    ensure_synthetic_assets_and_trusted_records(db)
    safe_name = Path(filename).name
    target = Path(get_settings().SYNTHETIC_DIR) / safe_name
    if not target.exists() or not target.is_file():
        raise HTTPException(status_code=404, detail="Synthetic sample not found.")
    media = "application/pdf" if safe_name.endswith(".pdf") else "image/png"
    return FileResponse(path=str(target), media_type=media, filename=safe_name)
