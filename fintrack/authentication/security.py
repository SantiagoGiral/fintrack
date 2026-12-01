"""Seguridad financiera: PBKDF2-HMAC-SHA256, JWT revocable y RBAC."""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

import jwt
from sqlalchemy.orm import Session

from fintrack.config import Settings, get_settings
from fintrack.models import User, UserSession

VALID_ROLES = ("admin", "business_owner", "analyst", "personal")

ROLE_PERMISSIONS: dict[str, set[str]] = {
    "personal": {
        "accounts:read",
        "accounts:write",
        "transactions:read",
        "transactions:write",
        "budgets:read",
        "budgets:write",
        "cashflow:read",
        "obligations:read",
        "obligations:write",
        "analytics:read",
        "reports:export",
        "assistant:ask",
    },
    "analyst": {
        "accounts:read",
        "transactions:read",
        "budgets:read",
        "cashflow:read",
        "obligations:read",
        "analytics:read",
        "reports:export",
        "assistant:ask",
    },
    "business_owner": {
        "accounts:read",
        "accounts:write",
        "transactions:read",
        "transactions:write",
        "budgets:read",
        "budgets:write",
        "cashflow:read",
        "obligations:read",
        "obligations:write",
        "analytics:read",
        "reports:export",
        "assistant:ask",
        "audit:read",
    },
    "admin": {
        "accounts:read",
        "accounts:write",
        "transactions:read",
        "transactions:write",
        "budgets:read",
        "budgets:write",
        "cashflow:read",
        "obligations:read",
        "obligations:write",
        "analytics:read",
        "reports:export",
        "assistant:ask",
        "audit:read",
        "users:admin",
    },
}


def has_permission(role: str, permission: str) -> bool:
    return permission in ROLE_PERMISSIONS.get(role, set())


def list_permissions(role: str) -> list[str]:
    return sorted(ROLE_PERMISSIONS.get(role, set()))


def hash_password(password: str, iterations: int | None = None) -> str:
    iters = iterations or get_settings().password_hash_iterations
    salt = secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iters)
    return f"pbkdf2_sha256${iters}${base64.b64encode(salt).decode('ascii')}${base64.b64encode(dk).decode('ascii')}"


def verify_password(password: str, stored_hash: str) -> bool:
    try:
        scheme, iter_str, salt_b64, dk_b64 = stored_hash.split("$", 3)
        if scheme != "pbkdf2_sha256":
            return False
        salt = base64.b64decode(salt_b64.encode("ascii"))
        expected = base64.b64decode(dk_b64.encode("ascii"))
        actual = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, int(iter_str))
        return hmac.compare_digest(actual, expected)
    except Exception:
        return False


def create_access_token(
    user: User,
    db: Session,
    *,
    ip_address: str | None = None,
    user_agent: str | None = None,
    settings: Settings | None = None,
) -> tuple[str, UserSession]:
    cfg = settings or get_settings()
    now = datetime.now(timezone.utc)
    expires_at = now + timedelta(minutes=cfg.jwt_expire_minutes)
    jti = uuid.uuid4().hex
    session_id = f"ft-sess-{uuid.uuid4().hex[:14]}"

    payload: dict[str, Any] = {
        "sub": str(user.id),
        "username": user.username,
        "role": user.role,
        "jti": jti,
        "sid": session_id,
        "iat": int(now.timestamp()),
        "exp": int(expires_at.timestamp()),
    }
    token = jwt.encode(payload, cfg.jwt_secret, algorithm=cfg.jwt_algorithm)

    sess = UserSession(
        id=session_id,
        user_id=user.id,
        token_jti=jti,
        ip_address=ip_address,
        user_agent=(user_agent or "")[:256] or None,
        is_revoked=False,
        created_at=now,
        expires_at=expires_at,
    )
    user.last_login_at = now
    db.add(sess)
    db.commit()
    db.refresh(sess)
    return token, sess


def decode_access_token(token: str, settings: Settings | None = None) -> dict[str, Any]:
    cfg = settings or get_settings()
    return jwt.decode(token, cfg.jwt_secret, algorithms=[cfg.jwt_algorithm])


def revoke_session(db: Session, token_jti: str) -> bool:
    sess = db.query(UserSession).filter(UserSession.token_jti == token_jti).first()
    if not sess:
        return False
    sess.is_revoked = True
    db.commit()
    return True
