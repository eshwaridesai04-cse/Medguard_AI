import json
from datetime import date
from typing import Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Response, UploadFile, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.models.report import ExtractedParameter, MedicalReport
from app.models.user import User
from app.nlp.medical_parser import parse_medical_report_text
from app.nlp.multilingual import build_multilingual_explanation
from app.ocr.extractor import extract_report_text
from app.security.audit import record_audit_event
from app.security.auth import authorize_report_access, get_current_user
from app.security.encryption import (
    decrypt_ocr_text,
    decrypt_report_file,
    delete_encrypted_blob,
    encrypt_report_artifacts,
    sha256_bytes,
    sha256_text,
)
from app.verification.verifier import verify_medical_report

router = APIRouter(prefix="/api/reports", tags=["Medical Reports"])

ALLOWED_MIME_TYPES = {"application/pdf", "image/jpeg", "image/jpg", "image/png"}
ALLOWED_EXTENSIONS = (".pdf", ".jpg", ".jpeg", ".png")
MAX_FILE_BYTES = 15 * 1024 * 1024  # 15 MB


def _serialize_report(report: MedicalReport, include_ocr_text: Optional[str] = None) -> dict:
    params = [
        {
            "id": p.id,
            "parameter_code": p.parameter_code,
            "parameter_name": p.parameter_name,
            "value_numeric": p.value_numeric,
            "value_text": p.value_text,
            "unit": p.unit,
            "ref_low": p.ref_low,
            "ref_high": p.ref_high,
            "status": p.status,
            "measured_at": p.measured_at,
            "confidence": p.confidence,
        }
        for p in report.parameters
    ]
    data = {
        "id": report.id,
        "patient_id": report.patient_id,
        "original_filename": report.original_filename,
        "mime_type": report.mime_type,
        "file_size_bytes": report.file_size_bytes,
        "sha256_hash": report.sha256_hash,
        "ocr_engine": report.ocr_engine,
        "ocr_confidence": report.ocr_confidence,
        "lab_name": report.lab_name,
        "report_date": report.report_date,
        "patient_name_on_report": report.patient_name_on_report,
        "report_category": report.report_category,
        "record_code": report.record_code,
        "is_synthetic": report.is_synthetic,
        "verification_status": report.verification_status,
        "verification_summary": report.verification_summary,
        "verification_details": json.loads(report.verification_details_json or "{}"),
        "trust_score": report.trust_score,
        "created_at": report.created_at.isoformat() if report.created_at else None,
        "parameters": params,
    }
    if include_ocr_text is not None:
        data["decrypted_ocr_text"] = include_ocr_text
    return data


@router.post("/upload", status_code=status.HTTP_201_CREATED)
async def upload_medical_report(
    file: UploadFile = File(...),
    is_synthetic: bool = Form(default=False),
    report_date_override: Optional[str] = Form(default=None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if current_user.role != "patient":
        raise HTTPException(
            status_code=403,
            detail="Only patient accounts can upload personal medical reports.",
        )

    filename = file.filename or "report"
    mime_type = (file.content_type or "").lower()
    if mime_type not in ALLOWED_MIME_TYPES and not filename.lower().endswith(ALLOWED_EXTENSIONS):
        raise HTTPException(status_code=400, detail="Only PDF, JPG, and PNG medical reports are supported.")

    file_bytes = await file.read()
    if not file_bytes:
        raise HTTPException(status_code=400, detail="Uploaded file is empty.")
    if len(file_bytes) > MAX_FILE_BYTES:
        raise HTTPException(status_code=413, detail="Uploaded file exceeds 15 MB limit.")

    # Step 1: OCR Extraction
    try:
        ocr_res = extract_report_text(file_bytes, mime_type, filename)
    except RuntimeError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    # Step 2: NLP Structured Medical Data Parsing
    parsed = parse_medical_report_text(ocr_res.text)
    if report_date_override:
        parsed.report_date = report_date_override.strip()

    # Step 3: Responsible Verification
    file_hash = sha256_bytes(file_bytes)
    text_hash = sha256_text(ocr_res.text)
    verification = verify_medical_report(
        db,
        patient=current_user,
        file_sha256=file_hash,
        text_sha256=text_hash,
        ocr_result=ocr_res,
        parsed=parsed,
    )

    # Step 4: AES-256-GCM Envelope Encryption of raw file & OCR text
    enc = encrypt_report_artifacts(file_bytes, ocr_res.text, current_user.id)

    details_dict = verification.to_details_dict()
    details_dict["ocr_warnings"] = ocr_res.warnings
    details_dict["image_quality"] = ocr_res.quality_metrics

    report = MedicalReport(
        patient_id=current_user.id,
        original_filename=filename,
        mime_type=mime_type or "application/octet-stream",
        file_size_bytes=len(file_bytes),
        sha256_hash=file_hash,
        text_hash=text_hash,
        encrypted_blob_path=enc["encrypted_blob_path"],
        encrypted_dek=enc["encrypted_dek"],
        file_nonce=enc["file_nonce"],
        encrypted_ocr_text=enc["encrypted_ocr_text"],
        ocr_nonce=enc["ocr_nonce"],
        ocr_engine=ocr_res.engine,
        ocr_confidence=ocr_res.confidence,
        lab_name=parsed.lab_name,
        report_date=parsed.report_date,
        patient_name_on_report=parsed.patient_name,
        report_category=parsed.report_category,
        record_code=parsed.record_code,
        is_synthetic=bool(is_synthetic or parsed.is_synthetic_marker),
        verification_status=verification.verification_status,
        verification_summary=verification.summary,
        verification_details_json=json.dumps(details_dict, ensure_ascii=False),
        trust_score=verification.trust_score,
    )
    db.add(report)
    db.commit()
    db.refresh(report)

    measured_date = parsed.report_date or date.today().isoformat()
    for p in parsed.parameters:
        db.add(
            ExtractedParameter(
                report_id=report.id,
                patient_id=current_user.id,
                parameter_code=p.code,
                parameter_name=p.name,
                value_numeric=p.value_numeric,
                value_text=p.value_text,
                unit=p.unit,
                ref_low=p.ref_low,
                ref_high=p.ref_high,
                status=p.status,
                measured_at=measured_date,
                confidence=p.confidence,
            )
        )
    db.commit()
    db.refresh(report)

    record_audit_event(
        db,
        actor_user_id=current_user.id,
        actor_email=current_user.email,
        actor_role=current_user.role,
        action="report_uploaded_and_encrypted",
        resource_type="medical_report",
        resource_id=str(report.id),
        details={
            "verification_status": report.verification_status,
            "parameters_extracted": len(parsed.parameters),
            "encryption": "AES-256-GCM",
        },
    )

    explanation = build_multilingual_explanation(
        report, report.parameters, lang=current_user.preferred_language
    )
    payload = _serialize_report(report, include_ocr_text=ocr_res.text)
    payload["explanation"] = explanation
    return payload


@router.get("")
def list_my_reports(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    reports = (
        db.query(MedicalReport)
        .filter(MedicalReport.patient_id == current_user.id)
        .order_by(MedicalReport.created_at.desc())
        .all()
    )
    return {"reports": [_serialize_report(r) for r in reports]}


@router.get("/{report_id}")
def get_report_detail(
    report_id: int,
    lang: Optional[str] = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    report = db.query(MedicalReport).filter(MedicalReport.id == report_id).first()
    if not report:
        raise HTTPException(status_code=404, detail="Medical report not found.")

    authorize_report_access(db, report, current_user, action="view_report")

    ocr_text = decrypt_ocr_text(
        report.encrypted_ocr_text, report.encrypted_dek, report.ocr_nonce, report.patient_id
    )
    target_lang = lang or current_user.preferred_language
    explanation = build_multilingual_explanation(report, report.parameters, lang=target_lang)

    record_audit_event(
        db,
        actor_user_id=current_user.id,
        actor_email=current_user.email,
        actor_role=current_user.role,
        action="report_viewed",
        resource_type="medical_report",
        resource_id=str(report.id),
        details={"language": target_lang},
    )

    payload = _serialize_report(report, include_ocr_text=ocr_text)
    payload["explanation"] = explanation
    return payload


@router.get("/{report_id}/explain")
def explain_report(
    report_id: int,
    lang: str = Query(default="en", pattern="^(en|kn|hi)$"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    report = db.query(MedicalReport).filter(MedicalReport.id == report_id).first()
    if not report:
        raise HTTPException(status_code=404, detail="Medical report not found.")

    authorize_report_access(db, report, current_user, action="explain_report")
    return build_multilingual_explanation(report, report.parameters, lang=lang)


@router.get("/{report_id}/file")
def download_decrypted_report_file(
    report_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    report = db.query(MedicalReport).filter(MedicalReport.id == report_id).first()
    if not report:
        raise HTTPException(status_code=404, detail="Medical report not found.")

    authorize_report_access(db, report, current_user, action="download_report_file")

    decrypted_bytes = decrypt_report_file(
        report.encrypted_blob_path,
        report.encrypted_dek,
        report.file_nonce,
        report.patient_id,
    )

    record_audit_event(
        db,
        actor_user_id=current_user.id,
        actor_email=current_user.email,
        actor_role=current_user.role,
        action="report_file_decrypted_for_owner_or_consent",
        resource_type="medical_report",
        resource_id=str(report.id),
    )

    return Response(
        content=decrypted_bytes,
        media_type=report.mime_type,
        headers={"Content-Disposition": f'inline; filename="{report.original_filename}"'},
    )


@router.delete("/{report_id}", status_code=status.HTTP_200_OK)
def delete_report(
    report_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    report = db.query(MedicalReport).filter(MedicalReport.id == report_id).first()
    if not report:
        raise HTTPException(status_code=404, detail="Medical report not found.")

    if report.patient_id != current_user.id:
        authorize_report_access(
            db, report, current_user, action="delete_report", allow_consented_doctor=False
        )

    blob_path = report.encrypted_blob_path
    db.delete(report)
    db.commit()
    delete_encrypted_blob(blob_path)

    record_audit_event(
        db,
        actor_user_id=current_user.id,
        actor_email=current_user.email,
        actor_role=current_user.role,
        action="report_deleted_by_patient",
        resource_type="medical_report",
        resource_id=str(report_id),
    )
    return {"deleted": True, "report_id": report_id}
