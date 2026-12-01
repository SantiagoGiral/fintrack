"""Pruebas de presupuestos mensuales, límites por categoría y alertas por exceso de gastos."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from sqlalchemy.orm import Session

from fintrack.accounts.service import AccountsService
from fintrack.budgets.service import BudgetsService
from fintrack.models import Category, User
from fintrack.transactions.service import TransactionsService


def test_budget_execution_warning_and_exceeded_alerts(db_session: Session) -> None:
    user = db_session.query(User).filter(User.username == "personal").first()
    assert user is not None

    acc = AccountsService(db_session).list_accounts(user.id)[0]
    cat = (
        db_session.query(Category)
        .filter(Category.user_id == user.id, Category.kind == "expense")
        .first()
    )
    assert cat is not None

    today = date.today()
    bud_svc = BudgetsService(db_session)
    tx_svc = TransactionsService(db_session)

    bud_svc.upsert_budget(
        user=user,
        year=today.year,
        month=today.month,
        category_id=cat.id,
        limit_amount=Decimal("500000"),
        alert_threshold_pct=Decimal("80"),
    )

    # 1. Gasto del 85% -> alerta 'warning'
    tx_svc.create_transaction(
        user=user,
        tx_type="expense",
        account_id=acc.id,
        category_id=cat.id,
        amount=Decimal("425000"),
        tx_date=today,
        description="Gasto inicial categoría",
    )
    st1 = bud_svc.get_budget_status(user, year=today.year, month=today.month)
    assert st1["warning_count"] == 1
    assert st1["exceeded_count"] == 0
    assert st1["budgets"][0]["execution_pct"] == 85.0
    assert st1["budgets"][0]["remaining_amount"] == "75000.0000"

    # 2. Gasto adicional de 125,000 -> total 550,000 (110%) -> alerta 'exceeded'
    tx_svc.create_transaction(
        user=user,
        tx_type="expense",
        account_id=acc.id,
        category_id=cat.id,
        amount=Decimal("125000"),
        tx_date=today,
        description="Gasto adicional que excede límite",
    )
    st2 = bud_svc.get_budget_status(user, year=today.year, month=today.month)
    assert st2["exceeded_count"] == 1
    assert st2["budgets"][0]["status"] == "exceeded"
    assert st2["budgets"][0]["execution_pct"] == 110.0
    assert st2["budgets"][0]["remaining_amount"] == "-50000.0000"
    assert any(a["severity"] == "critical" for a in st2["alerts"])
