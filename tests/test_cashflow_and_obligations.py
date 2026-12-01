"""Pruebas de flujo de caja acumulado, comparación de periodos y obligaciones/cuotas."""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy.orm import Session

from fintrack.accounts.service import AccountsService
from fintrack.cashflow.obligations import ObligationsService
from fintrack.cashflow.service import CashflowService
from fintrack.decimal_utils import ZERO, to_decimal
from fintrack.models import User


def test_monthly_cashflow_closing_balance_matches_sum_of_accounts(db_session: Session) -> None:
    demo = db_session.query(User).filter(User.username == "demo").first()
    assert demo is not None

    cf = CashflowService(db_session).monthly_cashflow(demo, months=6)
    accounts = AccountsService(db_session).list_accounts(demo.id)
    sum_accounts = sum((to_decimal(a.current_balance) for a in accounts), ZERO)

    # Propiedad contable fundamental: el saldo acumulado de cierre del flujo de caja
    # debe ser exactamente igual a la suma de los saldos actuales de todas las cuentas
    assert to_decimal(cf["closing_balance"]) == to_decimal(sum_accounts)
    assert len(cf["series"]) == 6


def test_obligation_payment_decrements_debt_and_account_balance(db_session: Session) -> None:
    user = db_session.query(User).filter(User.username == "personal").first()
    assert user is not None

    acc_svc = AccountsService(db_session)
    ob_svc = ObligationsService(db_session)
    acc = acc_svc.list_accounts(user.id)[0]
    bal_before = to_decimal(acc.current_balance)

    ob = ob_svc.create_obligation(
        user=user,
        title="Préstamo Equipo",
        creditor="Financiera Test",
        obligation_type="loan",
        total_amount=Decimal("1000000"),
        installment_amount=Decimal("250000"),
        total_installments=4,
        due_date=date.today() + timedelta(days=3),
    )

    cal = ob_svc.get_payment_calendar(user, horizon_days=30)
    assert cal["calendar"][0]["urgency"] == "due_soon"
    assert to_decimal(cal["total_remaining_debt"]) == Decimal("1000000.0000")

    updated_ob, payment = ob_svc.record_payment(
        user=user,
        obligation_id=ob.id,
        amount=Decimal("250000"),
        account_id=acc.id,
        notes="Primera cuota pagada",
    )
    db_session.refresh(acc)

    assert updated_ob.paid_installments == 1
    assert to_decimal(updated_ob.remaining_amount) == Decimal("750000.0000")
    assert payment.transaction_id is not None
    assert to_decimal(acc.current_balance) == to_decimal(bal_before - Decimal("250000"))
