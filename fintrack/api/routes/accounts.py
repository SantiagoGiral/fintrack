"""Endpoints de gestión de cuentas financieras, ajustes contables y verificación de saldos."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from fintrack.accounts.service import AccountsService
from fintrack.api.dependencies import get_client_ip, require_permission
from fintrack.api.schemas import AccountAdjustmentRequest, AccountCreateRequest, AccountUpdateRequest
from fintrack.authentication.audit import record_audit
from fintrack.database import get_db
from fintrack.decimal_utils import decimal_str, format_currency
from fintrack.models import Account, User

router = APIRouter(prefix="/accounts", tags=["Cuentas"])


def _serialize_account(acc: Account) -> dict:
    return {
        "id": acc.id,
        "name": acc.name,
        "account_type": acc.account_type,
        "institution": acc.institution,
        "currency": acc.currency,
        "initial_balance": decimal_str(acc.initial_balance),
        "current_balance": decimal_str(acc.current_balance),
        "current_balance_formatted": format_currency(acc.current_balance, acc.currency),
        "is_active": acc.is_active,
        "created_at": acc.created_at.isoformat(),
    }


@router.get("")
def list_accounts(
    user: User = Depends(require_permission("accounts:read")),
    db: Session = Depends(get_db),
) -> dict:
    svc = AccountsService(db)
    accounts = svc.list_accounts(user.id)
    return {
        "accounts": [_serialize_account(a) for a in accounts],
        "totals_by_currency": svc.total_balance_by_currency(user.id),
    }


@router.post("", status_code=status.HTTP_201_CREATED)
def create_account(
    payload: AccountCreateRequest,
    request: Request,
    user: User = Depends(require_permission("accounts:write")),
    db: Session = Depends(get_db),
) -> dict:
    try:
        acc = AccountsService(db).create_account(
            user=user,
            name=payload.name,
            account_type=payload.account_type,
            initial_balance=payload.initial_balance,
            currency=payload.currency,
            institution=payload.institution,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    record_audit(
        db,
        action="account.create",
        resource_type="account",
        resource_id=str(acc.id),
        user=user,
        ip_address=get_client_ip(request),
        details={"name": acc.name, "currency": acc.currency, "initial_balance": decimal_str(acc.initial_balance)},
    )
    return _serialize_account(acc)


@router.patch("/{account_id}")
def update_account(
    account_id: int,
    payload: AccountUpdateRequest,
    user: User = Depends(require_permission("accounts:write")),
    db: Session = Depends(get_db),
) -> dict:
    try:
        acc = AccountsService(db).update_account(
            user=user,
            account_id=account_id,
            name=payload.name,
            institution=payload.institution,
            is_active=payload.is_active,
        )
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return _serialize_account(acc)


@router.post("/{account_id}/adjustments")
def register_adjustment(
    account_id: int,
    payload: AccountAdjustmentRequest,
    request: Request,
    user: User = Depends(require_permission("accounts:write")),
    db: Session = Depends(get_db),
) -> dict:
    try:
        acc, tx = AccountsService(db).register_adjustment(
            user=user,
            account_id=account_id,
            delta_amount=payload.delta_amount,
            reason=payload.reason,
            tx_date=payload.tx_date,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    record_audit(
        db,
        action="account.adjustment",
        resource_type="account",
        resource_id=str(acc.id),
        user=user,
        ip_address=get_client_ip(request),
        details={"delta": decimal_str(payload.delta_amount), "reason": payload.reason, "transaction_id": tx.id},
    )
    return {"account": _serialize_account(acc), "adjustment_transaction_id": tx.id}


@router.get("/{account_id}/verify")
def verify_account_balance(
    account_id: int,
    user: User = Depends(require_permission("accounts:read")),
    db: Session = Depends(get_db),
) -> dict:
    try:
        return AccountsService(db).verify_account_integrity(user.id, account_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
