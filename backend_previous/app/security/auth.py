from datetime import datetime, timedelta, timezone
from typing import Callable, Iterable, Optional

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import get_db
from app.models.privacy import ConsentGrant
from app.models.report import MedicalReport
from app.models.user import User
from app.security.audit import record_audit_event

bearer_scheme = HTTPBearer(auto_error=False)


def create_access_token(user: User) -> str:
    """Create a signed JWT containing user ID, email, and RBAC role."""
    settings = get_settings()
    now = datetime.now(timezone.utc)
    expire = now + timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
    payload = {
        "sub": str(user.id),
        "email": user.email,
        "role": user.role,
        "iat": int(now.timestamp()),
        "exp": int(expire.timestamp()),
    }
    return jwt.encode(payload, settings.JWT_SECRET_KEY, algorithm=settings.JWT_ALGORITHM)


def decode_access_token(token: str) -> dict:
    settings = get_settings()
    try:
        return jwt.decode(token, settings.JWT_SECRET_KEY, algorithms=[settings.JWT_ALGORITHM])
    except jwt.ExpiredSignatureError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication token has expired.",
        ) from exc
    except jwt.InvalidTokenError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid authentication token.",
        ) from exc


def get_current_user(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> User:
    if credentials is None or not credentials.credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing bearer authentication token.",
        )
    payload = decode_access_token(credentials.credentials)
    user_id = int(payload["sub"])
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User account not found.")
    return user


def require_roles(allowed_roles: Iterable[str]) -> Callable:
    allowed = set(allowed_roles)

    def _dependency(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> User:
        if current_user.role not in allowed:
            record_audit_event(
                db,
                actor_user_id=current_user.id,
                actor_email=current_user.email,
                actor_role=current_user.role,
                action="rbac_access_denied",
                resource_type="endpoint",
                outcome="denied",
                details={"required_roles": sorted(allowed)},
            )
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Insufficient role permissions for this resource.",
            )
        return current_user

    return _dependency


def has_active_consent(db: Session, patient_id: int, doctor: User, required_scope: str = "read_reports") -> bool:
    """Check whether a doctor has an active, non-expired, non-revoked consent from the patient."""
    now = datetime.now(timezone.utc)
    grants = (
        db.query(ConsentGrant)
        .filter(
            ConsentGrant.patient_id == patient_id,
            ConsentGrant.revoked_at.is_(None),
            (ConsentGrant.grantee_user_id == doctor.id) | (ConsentGrant.grantee_email == doctor.email),
        )
        .all()
    )
    for grant in grants:
        if grant.expires_at is not None:
            exp = grant.expires_at
            if exp.tzinfo is None:
                exp = exp.replace(tzinfo=timezone.utc)
            if exp < now:
                continue
        if grant.scope == "full" or grant.scope == required_scope:
            return True
    return False


def authorize_report_access(
    db: Session,
    report: MedicalReport,
    current_user: User,
    *,
    action: str = "view_report",
    allow_consented_doctor: bool = True,
) -> None:
    """
    Enforce patient-specific access control:
    - Owners (patient_id == current_user.id) always have access.
    - Doctors only have access if an active patient ConsentGrant exists.
    - Admins & other patients CANNOT read another patient's decrypted medical report (privacy by design).
    """
    if report.patient_id == current_user.id:
        return

    if allow_consented_doctor and current_user.role == "doctor":
        if has_active_consent(db, report.patient_id, current_user, required_scope="read_reports"):
            return

    record_audit_event(
        db,
        actor_user_id=current_user.id,
        actor_email=current_user.email,
        actor_role=current_user.role,
        action=f"{action}_denied",
        resource_type="medical_report",
        resource_id=str(report.id),
        outcome="denied",
        details={"owner_patient_id": report.patient_id},
    )
    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail="Access denied: you do not have ownership or active patient consent for this report.",
    )
