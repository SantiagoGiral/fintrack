"""Auditoría inmutable de operaciones financieras y de seguridad."""

from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from fintrack.models import AuditLog, User


def record_audit(
    db: Session,
    *,
    action: str,
    resource_type: str,
    resource_id: str | None = None,
    user: User | None = None,
    username: str | None = None,
    ip_address: str | None = None,
    status: str = "success",
    details: dict[str, Any] | None = None,
) -> AuditLog:
    row = AuditLog(
        user_id=user.id if user else None,
        username=user.username if user else (username or "system"),
        action=action,
        resource_type=resource_type,
        resource_id=str(resource_id) if resource_id is not None else None,
        ip_address=ip_address,
        status=status,
        details=details or {},
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return row
