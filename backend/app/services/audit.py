"""Write Audit Events. Never pass passwords, tokens, keys, answers or report text in details."""

import uuid

from sqlalchemy.orm import Session

from app.models import AuditEvent

# Keys that must never appear in audit details.
_FORBIDDEN_KEYS = {"password", "token", "api_key", "secret", "answer", "answers", "content", "text"}


def record(
    db: Session,
    *,
    action: str,
    clinic_id: uuid.UUID | None,
    actor_user_id: uuid.UUID | None = None,
    actor_type: str = "staff",
    target_type: str | None = None,
    target_id: uuid.UUID | str | None = None,
    details: dict | None = None,
) -> AuditEvent:
    """Add an Audit Event to the current transaction (committed with the action it describes)."""
    safe_details = dict(details or {})
    leaked = _FORBIDDEN_KEYS.intersection(k.lower() for k in safe_details)
    if leaked:
        raise ValueError(f"Audit details must not contain: {sorted(leaked)}")
    event = AuditEvent(
        id=uuid.uuid4(),
        clinic_id=clinic_id,
        actor_type=actor_type,
        actor_user_id=actor_user_id,
        action=action,
        target_type=target_type,
        target_id=str(target_id) if target_id is not None else None,
        details=safe_details,
    )
    db.add(event)
    return event
