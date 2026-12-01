"""Módulo de autenticación, autorización RBAC y auditoría financiera."""

from fintrack.authentication.audit import record_audit
from fintrack.authentication.security import (
    ROLE_PERMISSIONS,
    VALID_ROLES,
    create_access_token,
    decode_access_token,
    has_permission,
    hash_password,
    list_permissions,
    revoke_session,
    verify_password,
)

__all__ = [
    "ROLE_PERMISSIONS",
    "VALID_ROLES",
    "create_access_token",
    "decode_access_token",
    "has_permission",
    "hash_password",
    "list_permissions",
    "record_audit",
    "revoke_session",
    "verify_password",
]
