"""Endpoints de presupuestos mensuales y alertas de exceso de gastos."""

from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from fintrack.api.dependencies import get_client_ip, require_permission
from fintrack.api.schemas import BudgetUpsertRequest
from fintrack.authentication.audit import record_audit
from fintrack.budgets.service import BudgetsService
from fintrack.database import get_db
from fintrack.decimal_utils import decimal_str
from fintrack.models import User

router = APIRouter(prefix="/budgets", tags=["Presupuestos"])


@router.get("")
def get_budgets_status(
    year: int | None = None,
    month: int | None = None,
    user: User = Depends(require_permission("budgets:read")),
    db: Session = Depends(get_db),
) -> dict:
    today = date.today()
    return BudgetsService(db).get_budget_status(user, year=year or today.year, month=month or today.month)


@router.post("")
def upsert_budget(
    payload: BudgetUpsertRequest,
    request: Request,
    user: User = Depends(require_permission("budgets:write")),
    db: Session = Depends(get_db),
) -> dict:
    try:
        b = BudgetsService(db).upsert_budget(
            user=user,
            year=payload.year,
            month=payload.month,
            limit_amount=payload.limit_amount,
            category_id=payload.category_id,
            alert_threshold_pct=payload.alert_threshold_pct,
            notes=payload.notes,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    record_audit(
        db,
        action="budget.upsert",
        resource_type="budget",
        resource_id=str(b.id),
        user=user,
        ip_address=get_client_ip(request),
        details={"period": f"{b.year}-{b.month:02d}", "limit": decimal_str(b.limit_amount)},
    )
    return BudgetsService(db).get_budget_status(user, year=payload.year, month=payload.month)
