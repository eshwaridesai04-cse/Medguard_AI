import uuid
from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import insert
from sqlalchemy.orm import Session

from app.database.connection import set_rls_user_context
from app.models.audit import AuditLog


def record_audit_log(
    db: Session,
    *,
    actor_user_id: Optional[uuid.UUID],
    action: str,
    resource_type: str,
    resource_id: Optional[uuid.UUID] = None,
    outcome: str = "success",
) -> Optional[AuditLog]:
    """
    Persist a non-sensitive audit event via parameterized SQLAlchemy.
    Never logs passwords, access tokens, encryption keys, or medical report contents.
    """
    if actor_user_id is None:
        # Anonymous events (e.g. unknown email login attempt): insert without RETURNING
        # so audit_logs SELECT RLS policy remains strictly actor_user_id = current_user.
        db.execute(
            insert(AuditLog).values(
                id=uuid.uuid4(),
                actor_user_id=None,
                action=action,
                resource_type=resource_type,
                resource_id=resource_id,
                timestamp=datetime.now(timezone.utc),
                outcome=outcome,
            )
        )
        db.commit()
        return None

    set_rls_user_context(db, actor_user_id)
    event = AuditLog(
        actor_user_id=actor_user_id,
        action=action,
        resource_type=resource_type,
        resource_id=resource_id,
        outcome=outcome,
    )
    db.add(event)
    db.flush()
    db.commit()
    return event
