import json
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.models.privacy import AuditLog, ConsentGrant
from app.models.report import MedicalReport
from app.models.user import User
from app.schemas.api_schemas import ConsentCreateRequest
from app.security.audit import record_audit_event
from app.security.auth import get_current_user, has_active_consent

router = APIRouter(prefix="/api/privacy", tags=["Privacy & Consent"])


@router.get("/overview")
def privacy_overview(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    reports_count = db.query(MedicalReport).filter(MedicalReport.patient_id == current_user.id).count()
    active_consents = (
        db.query(ConsentGrant)
        .filter(ConsentGrant.patient_id == current_user.id, ConsentGrant.revoked_at.is_(None))
        .count()
    )
    audit_count = db.query(AuditLog).filter(AuditLog.actor_user_id == current_user.id).count()

    return {
        "patient_id": current_user.id,
        "encryption_algorithm": "AES-256-GCM (Envelope Per-Report DEK)",
        "password_hashing": "Argon2id",
        "access_control": "JWT + RBAC + Patient-Specific Ownership & Consent",
        "encrypted_reports_count": reports_count,
        "active_consent_grants": active_consents,
        "audit_events_count": audit_count,
        "developer_access_policy": "Zero routine developer access to decrypted patient reports.",
    }


@router.get("/consents")
def list_consents(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    grants = (
        db.query(ConsentGrant)
        .filter(ConsentGrant.patient_id == current_user.id)
        .order_by(ConsentGrant.created_at.desc())
        .all()
    )
    return {
        "consents": [
            {
                "id": g.id,
                "grantee_email": g.grantee_email,
                "scope": g.scope,
                "purpose": g.purpose,
                "expires_at": g.expires_at.isoformat() if g.expires_at else None,
                "revoked_at": g.revoked_at.isoformat() if g.revoked_at else None,
                "is_active": g.revoked_at is None,
                "created_at": g.created_at.isoformat() if g.created_at else None,
            }
            for g in grants
        ]
    }


@router.post("/consents", status_code=status.HTTP_201_CREATED)
def grant_consent(
    payload: ConsentCreateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if current_user.role != "patient":
        raise HTTPException(status_code=403, detail="Only patients can grant consent to their records.")

    grantee_email = payload.grantee_email.strip().lower()
    if grantee_email == current_user.email:
        raise HTTPException(status_code=400, detail="You already own your records.")

    grantee = db.query(User).filter(User.email == grantee_email).first()
    expires_at = datetime.now(timezone.utc) + timedelta(days=payload.expires_in_days)

    grant = ConsentGrant(
        patient_id=current_user.id,
        grantee_email=grantee_email,
        grantee_user_id=grantee.id if grantee else None,
        scope=payload.scope,
        purpose=payload.purpose,
        expires_at=expires_at,
    )
    db.add(grant)
    db.commit()
    db.refresh(grant)

    record_audit_event(
        db,
        actor_user_id=current_user.id,
        actor_email=current_user.email,
        actor_role=current_user.role,
        action="consent_granted",
        resource_type="consent_grant",
        resource_id=str(grant.id),
        details={"grantee_email": grantee_email, "scope": payload.scope},
    )
    return {
        "id": grant.id,
        "grantee_email": grant.grantee_email,
        "scope": grant.scope,
        "purpose": grant.purpose,
        "expires_at": grant.expires_at.isoformat() if grant.expires_at else None,
        "is_active": True,
    }


@router.delete("/consents/{consent_id}")
def revoke_consent(
    consent_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    grant = db.query(ConsentGrant).filter(ConsentGrant.id == consent_id).first()
    if not grant or grant.patient_id != current_user.id:
        raise HTTPException(status_code=404, detail="Consent grant not found.")

    grant.revoked_at = datetime.now(timezone.utc)
    db.commit()

    record_audit_event(
        db,
        actor_user_id=current_user.id,
        actor_email=current_user.email,
        actor_role=current_user.role,
        action="consent_revoked",
        resource_type="consent_grant",
        resource_id=str(grant.id),
        details={"grantee_email": grant.grantee_email},
    )
    return {"revoked": True, "consent_id": consent_id}


@router.get("/doctor/shared-patients")
def list_shared_reports_for_doctor(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Allow doctors to list only reports for patients who granted them active consent."""
    if current_user.role != "doctor":
        raise HTTPException(status_code=403, detail="Doctor role required.")

    grants = (
        db.query(ConsentGrant)
        .filter(
            ConsentGrant.revoked_at.is_(None),
            (ConsentGrant.grantee_user_id == current_user.id)
            | (ConsentGrant.grantee_email == current_user.email),
        )
        .all()
    )
    shared = []
    seen_patients: set[int] = set()
    for g in grants:
        if g.patient_id in seen_patients:
            continue
        if not has_active_consent(db, g.patient_id, current_user, required_scope="read_reports"):
            continue
        seen_patients.add(g.patient_id)
        patient = db.query(User).filter(User.id == g.patient_id).first()
        reports = (
            db.query(MedicalReport)
            .filter(MedicalReport.patient_id == g.patient_id)
            .order_by(MedicalReport.created_at.desc())
            .all()
        )
        shared.append(
            {
                "patient_id": g.patient_id,
                "patient_name": patient.full_name if patient else f"Patient #{g.patient_id}",
                "scope": g.scope,
                "reports": [
                    {
                        "id": r.id,
                        "original_filename": r.original_filename,
                        "report_date": r.report_date,
                        "verification_status": r.verification_status,
                        "trust_score": r.trust_score,
                    }
                    for r in reports
                ],
            }
        )
    return {"shared_patients": shared}


@router.get("/audit-logs")
def get_my_audit_logs(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    logs = (
        db.query(AuditLog)
        .filter(AuditLog.actor_user_id == current_user.id)
        .order_by(AuditLog.created_at.desc())
        .limit(100)
        .all()
    )
    return {
        "audit_logs": [
            {
                "id": l.id,
                "action": l.action,
                "resource_type": l.resource_type,
                "resource_id": l.resource_id,
                "outcome": l.outcome,
                "details": json.loads(l.details_json or "{}"),
                "created_at": l.created_at.isoformat() if l.created_at else None,
            }
            for l in logs
        ]
    }
