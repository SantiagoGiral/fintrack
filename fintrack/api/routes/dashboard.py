"""Endpoint consolidado del Dashboard Ejecutivo de FINTRACK."""

from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from fintrack.accounts.service import AccountsService
from fintrack.analytics.intelligence import FinancialIntelligenceService
from fintrack.api.dependencies import require_permission
from fintrack.budgets.service import BudgetsService
from fintrack.cashflow.obligations import ObligationsService
from fintrack.cashflow.service import CashflowService, _shift_month
from fintrack.database import get_db
from fintrack.decimal_utils import ZERO, format_currency
from fintrack.models import User

router = APIRouter(prefix="/dashboard", tags=["Dashboard Financiero"])


@router.get("/summary")
def get_dashboard_summary(
    year: int | None = None,
    month: int | None = None,
    user: User = Depends(require_permission("cashflow:read")),
    db: Session = Depends(get_db),
) -> dict:
    today = date.today()
    y = year or today.year
    m = month or today.month
    py, pm = _shift_month(y, m, -1)

    acc_svc = AccountsService(db)
    cf_svc = CashflowService(db)
    bud_svc = BudgetsService(db)
    ob_svc = ObligationsService(db)
    intel_svc = FinancialIntelligenceService(db)

    totals_by_curr = acc_svc.total_balance_by_currency(user.id)
    primary_balance = totals_by_curr.get(
        user.currency,
        {"amount": "0.0000", "formatted": format_currency(ZERO, user.currency)},
    )
    comparison = cf_svc.compare_periods(user, year_a=y, month_a=m, year_b=py, month_b=pm)
    cashflow = cf_svc.monthly_cashflow(user, months=6, reference_date=date(y, m, 1))
    budgets = bud_svc.get_budget_status(user, year=y, month=m)
    obligations = ob_svc.get_payment_calendar(user, horizon_days=30)
    projection = intel_svc.project_finances(user, horizon_months=3, history_months=6, reference_date=date(y, m, 1))

    return {
        "currency": user.currency,
        "period": f"{y:04d}-{m:02d}",
        "kpis": {
            "total_balance": primary_balance,
            "totals_by_currency": totals_by_curr,
            "monthly_income": comparison["current_period"]["income"],
            "monthly_income_formatted": comparison["current_period"]["income_formatted"],
            "monthly_expenses": comparison["current_period"]["expenses"],
            "monthly_expenses_formatted": comparison["current_period"]["expenses_formatted"],
            "monthly_savings": comparison["current_period"]["savings"],
            "monthly_savings_formatted": comparison["current_period"]["savings_formatted"],
            "savings_rate_pct": comparison["current_period"]["savings_rate_pct"],
            "deltas": comparison["deltas"],
            "budget_alerts_count": len(budgets["alerts"]),
            "upcoming_obligations_30d": obligations["upcoming_due_formatted"],
        },
        "top_expense_categories": comparison["current_period"]["top_expense_categories"],
        "monthly_cashflow": cashflow["series"],
        "projections": projection["projections"],
        "budget_alerts": budgets["alerts"],
    }
