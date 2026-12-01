"""Endpoints de registro, login, logout, perfiles financieros y auditoría."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from fintrack.api.dependencies import (
    get_client_ip,
    get_current_session_and_user,
    get_current_user,
    require_permission,
)
from fintrack.api.schemas import LoginRequest, ProfileUpdateRequest, RegisterRequest, UserResponse
from fintrack.authentication.audit import record_audit
from fintrack.authentication.security import (
    create_access_token,
    hash_password,
    list_permissions,
    revoke_session,
    verify_password,
)
from fintrack.database import get_db
from fintrack.decimal_utils import SUPPORTED_CURRENCIES, validate_currency
from fintrack.models import AuditLog, User, UserSession
from fintrack.seed import ensure_default_categories

router = APIRouter(tags=["Autenticación y Perfiles"])


def _serialize_user(user: User) -> UserResponse:
    return UserResponse(
        id=user.id,
        username=user.username,
        email=user.email,
        full_name=user.full_name,
        role=user.role,
        profile_type=user.profile_type,
        business_name=user.business_name,
        currency=user.currency,
        locale=user.locale,
        permissions=list_permissions(user.role),
        created_at=user.created_at,
    )


@router.get("/currencies")
def list_supported_currencies() -> dict:
    return {"default": "COP", "currencies": SUPPORTED_CURRENCIES}


@router.post("/auth/register", status_code=status.HTTP_201_CREATED)
def register(payload: RegisterRequest, request: Request, db: Session = Depends(get_db)) -> dict:
    if db.query(User).filter((User.username == payload.username.strip()) | (User.email == payload.email.strip().lower())).first():
        raise HTTPException(status_code=409, detail="El nombre de usuario o correo ya está registrado.")

    try:
        curr = validate_currency(payload.currency)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    role = "business_owner" if payload.profile_type in ("entrepreneur", "sme") else "personal"
    user = User(
        username=payload.username.strip(),
        email=payload.email.strip().lower(),
        full_name=payload.full_name.strip(),
        password_hash=hash_password(payload.password),
        role=role,
        profile_type=payload.profile_type,
        business_name=payload.business_name.strip() if payload.business_name else None,
        currency=curr,
        locale=payload.locale or SUPPORTED_CURRENCIES[curr]["locale"],
        is_active=True,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    ensure_default_categories(db, user.id)

    token, sess = create_access_token(
        user, db, ip_address=get_client_ip(request), user_agent=request.headers.get("user-agent")
    )
    record_audit(
        db,
        action="auth.register",
        resource_type="user",
        resource_id=str(user.id),
        user=user,
        ip_address=get_client_ip(request),
        details={"currency": user.currency, "profile_type": user.profile_type},
    )
    return {
        "access_token": token,
        "token_type": "bearer",
        "session_id": sess.id,
        "user": _serialize_user(user),
    }


@router.post("/auth/login")
def login(payload: LoginRequest, request: Request, db: Session = Depends(get_db)) -> dict:
    ip = get_client_ip(request)
    user = db.query(User).filter(User.username == payload.username.strip()).first()
    if not user or not verify_password(payload.password, user.password_hash):
        record_audit(
            db,
            action="auth.login",
            resource_type="session",
            username=payload.username.strip(),
            ip_address=ip,
            status="failure",
        )
        raise HTTPException(status_code=401, detail="Credenciales inválidas.")

    token, sess = create_access_token(user, db, ip_address=ip, user_agent=request.headers.get("user-agent"))
    record_audit(db, action="auth.login", resource_type="session", resource_id=sess.id, user=user, ip_address=ip)
    return {
        "access_token": token,
        "token_type": "bearer",
        "session_id": sess.id,
        "expires_at": sess.expires_at.isoformat(),
        "user": _serialize_user(user),
    }


@router.post("/auth/logout")
def logout(
    request: Request,
    pair: tuple[User, UserSession] = Depends(get_current_session_and_user),
    db: Session = Depends(get_db),
) -> dict[str, str]:
    user, sess = pair
    revoke_session(db, sess.token_jti)
    record_audit(db, action="auth.logout", resource_type="session", resource_id=sess.id, user=user, ip_address=get_client_ip(request))
    return {"message": "Sesión cerrada correctamente."}


@router.get("/auth/me", response_model=UserResponse)
def me(user: User = Depends(get_current_user)) -> UserResponse:
    return _serialize_user(user)


@router.patch("/auth/profile", response_model=UserResponse)
def update_profile(
    payload: ProfileUpdateRequest,
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> UserResponse:
    if payload.full_name is not None:
        user.full_name = payload.full_name.strip()
    if payload.profile_type is not None:
        user.profile_type = payload.profile_type.strip()
    if payload.business_name is not None:
        user.business_name = payload.business_name.strip() or None
    if payload.currency is not None:
        try:
            user.currency = validate_currency(payload.currency)
            if payload.locale is None:
                user.locale = SUPPORTED_CURRENCIES[user.currency]["locale"]
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
    if payload.locale is not None:
        user.locale = payload.locale.strip()

    db.commit()
    db.refresh(user)
    record_audit(
        db,
        action="profile.update",
        resource_type="user",
        resource_id=str(user.id),
        user=user,
        ip_address=get_client_ip(request),
        details={"currency": user.currency, "locale": user.locale},
    )
    return _serialize_user(user)


@router.get("/audit-logs")
def get_audit_logs(
    limit: int = 80,
    user: User = Depends(require_permission("audit:read")),
    db: Session = Depends(get_db),
) -> list[dict]:
    q = db.query(AuditLog)
    if user.role != "admin":
        q = q.filter(AuditLog.user_id == user.id)
    rows = q.order_by(AuditLog.created_at.desc()).limit(min(300, max(1, limit))).all()
    return [
        {
            "id": r.id,
            "username": r.username,
            "action": r.action,
            "resource_type": r.resource_type,
            "resource_id": r.resource_id,
            "status": r.status,
            "details": r.details,
            "created_at": r.created_at.isoformat(),
        }
        for r in rows
    ]
