import json
from typing import Any, Optional
from sqlalchemy.orm import Session

from app.models.privacy import AuditLog


def record_audit_event(
    db: Session,
    *,
    actor_user_id: Optional[int],
    actor_email: Optional[str],
    actor_role: str,
    action: str,
    resource_type: str,
    resource_id: Optional[str] = None,
    outcome: str = "success",
    details: Optional[dict[str, Any]] = None,
) -> AuditLog:
    """Write an audit entry without exposing sensitive medical report text."""
    entry = AuditLog(
        actor_user_id=actor_user_id,
        actor_email=actor_email,
        actor_role=actor_role,
        action=action,
        resource_type=resource_type,
        resource_id=str(resource_id) if resource_id is not None else None,
        outcome=outcome,
        details_json=json.dumps(details or {}, ensure_ascii=False),
    )
    db.add(entry)
    db.commit()
    db.refresh(entry)
    return entry
