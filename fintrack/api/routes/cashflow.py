"""Endpoints de flujo de caja, comparación entre periodos, obligaciones y calendario de pagos."""

from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from fintrack.api.dependencies import get_client_ip, require_permission
from fintrack.api.schemas import ObligationCreateRequest, ObligationPaymentRequest
from fintrack.authentication.audit import record_audit
from fintrack.cashflow.obligations import ObligationsService
from fintrack.cashflow.service import CashflowService, _shift_month
from fintrack.database import get_db
from fintrack.decimal_utils import decimal_str
from fintrack.models import User

router = APIRouter(tags=["Flujo de Caja y Obligaciones"])


@router.get("/cashflow/monthly")
def get_monthly_cashflow(
    months: int = 6,
    user: User = Depends(require_permission("cashflow:read")),
    db: Session = Depends(get_db),
) -> dict:
    return CashflowService(db).monthly_cashflow(user, months=min(24, max(1, months)))


@router.get("/cashflow/compare")
def compare_cashflow_periods(
    year_a: int | None = None,
    month_a: int | None = None,
    year_b: int | None = None,
    month_b: int | None = None,
    user: User = Depends(require_permission("cashflow:read")),
    db: Session = Depends(get_db),
) -> dict:
    today = date.today()
    ya = year_a or today.year
    ma = month_a or today.month
    py, pm = _shift_month(ya, ma, -1)
    yb = year_b or py
    mb = month_b or pm
    return CashflowService(db).compare_periods(user, year_a=ya, month_a=ma, year_b=yb, month_b=mb)


@router.get("/obligations")
def list_obligations_and_calendar(
    horizon_days: int = 60,
    user: User = Depends(require_permission("obligations:read")),
    db: Session = Depends(get_db),
) -> dict:
    return ObligationsService(db).get_payment_calendar(user, horizon_days=min(365, max(7, horizon_days)))


@router.post("/obligations", status_code=status.HTTP_201_CREATED)
def create_obligation(
    payload: ObligationCreateRequest,
    request: Request,
    user: User = Depends(require_permission("obligations:write")),
    db: Session = Depends(get_db),
) -> dict:
    try:
        ob = ObligationsService(db).create_obligation(
            user=user,
            title=payload.title,
            creditor=payload.creditor,
            obligation_type=payload.obligation_type,
            total_amount=payload.total_amount,
            installment_amount=payload.installment_amount,
            total_installments=payload.total_installments,
            due_date=payload.due_date,
            interest_rate_pct=payload.interest_rate_pct,
            currency=payload.currency,
            notes=payload.notes,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    record_audit(
        db,
        action="obligation.create",
        resource_type="obligation",
        resource_id=str(ob.id),
        user=user,
        ip_address=get_client_ip(request),
        details={"title": ob.title, "total_amount": decimal_str(ob.total_amount)},
    )
    return {"id": ob.id, "title": ob.title, "remaining_amount": decimal_str(ob.remaining_amount), "due_date": ob.due_date.isoformat()}


@router.post("/obligations/{obligation_id}/payments")
def register_obligation_payment(
    obligation_id: int,
    payload: ObligationPaymentRequest,
    request: Request,
    user: User = Depends(require_permission("obligations:write")),
    db: Session = Depends(get_db),
) -> dict:
    try:
        ob, payment = ObligationsService(db).record_payment(
            user=user,
            obligation_id=obligation_id,
            amount=payload.amount,
            payment_date=payload.payment_date,
            account_id=payload.account_id,
            notes=payload.notes,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    record_audit(
        db,
        action="obligation.payment",
        resource_type="obligation",
        resource_id=str(ob.id),
        user=user,
        ip_address=get_client_ip(request),
        details={"amount": decimal_str(payment.amount), "installment": payment.installment_number},
    )
    return {
        "obligation_id": ob.id,
        "status": ob.status,
        "remaining_amount": decimal_str(ob.remaining_amount),
        "paid_installments": ob.paid_installments,
        "next_due_date": ob.due_date.isoformat(),
        "payment_id": payment.id,
        "transaction_id": payment.transaction_id,
    }
