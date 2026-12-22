from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.models.user import User
from app.security.auth import get_current_user, has_active_consent
from app.tracking.longitudinal import compute_longitudinal_trends

router = APIRouter(prefix="/api/tracking", tags=["Longitudinal Health Tracking"])


@router.get("/trends")
def get_health_trends(
    parameter_code: Optional[str] = Query(default=None),
    patient_id: Optional[int] = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    target_patient_id = current_user.id
    if patient_id is not None and patient_id != current_user.id:
        if current_user.role == "doctor" and has_active_consent(
            db, patient_id, current_user, required_scope="read_trends"
        ):
            target_patient_id = patient_id
        else:
            raise HTTPException(
                status_code=403,
                detail="Access denied to longitudinal health records for another patient.",
            )

    return compute_longitudinal_trends(db, target_patient_id, parameter_code=parameter_code)
