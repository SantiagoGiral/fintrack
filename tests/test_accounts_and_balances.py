"""Pruebas de precisión contable Decimal, cuentas, ajustes y conciliación de saldos."""

from __future__ import annotations

from decimal import Decimal

from sqlalchemy.orm import Session

from fintrack.accounts.service import AccountsService
from fintrack.decimal_utils import format_currency, to_decimal
from fintrack.models import User
from fintrack.transactions.service import TransactionsService


def test_decimal_precision_avoids_floating_point_drift(db_session: Session) -> None:
    user = db_session.query(User).filter(User.username == "personal").first()
    assert user is not None

    acc_svc = AccountsService(db_session)
    tx_svc = TransactionsService(db_session)

    acc = acc_svc.create_account(
        user=user,
        name="Cuenta Precisión USD",
        account_type="bank",
        currency="USD",
        initial_balance=Decimal("0.10"),
    )
    # Clásico caso donde float falla (0.1 + 0.2 = 0.30000000000000004)
    tx_svc.create_transaction(
        user=user,
        tx_type="income",
        account_id=acc.id,
        amount=Decimal("0.20"),
        tx_date=__import__("datetime").date.today(),
        description="Ingreso exacto 0.20",
    )
    tx_svc.create_transaction(
        user=user,
        tx_type="income",
        account_id=acc.id,
        amount=Decimal("1000.3333"),
        tx_date=__import__("datetime").date.today(),
        description="Ingreso fraccional 4 decimales",
    )
    tx_svc.create_transaction(
        user=user,
        tx_type="income",
        account_id=acc.id,
        amount=Decimal("2000.6667"),
        tx_date=__import__("datetime").date.today(),
        description="Complemento exacto",
    )

    db_session.refresh(acc)
    assert to_decimal(acc.current_balance) == Decimal("3001.3000")

    audit = acc_svc.verify_account_integrity(user.id, acc.id)
    assert audit["is_balanced"] is True
    assert audit["difference"] == "0.0000"
    assert audit["recomputed_balance"] == "3001.3000"


def test_currency_formatting_cop_and_international() -> None:
    assert format_currency(Decimal("1250000"), "COP") == "$ 1.250.000"
    assert format_currency(Decimal("1250.50"), "USD") == "US$ 1,250.50"
    assert format_currency(Decimal("1250.50"), "EUR") == "1.250,50 €"


def test_account_adjustment_updates_balance_and_reconciles(db_session: Session) -> None:
    user = db_session.query(User).filter(User.username == "demo").first()
    assert user is not None

    acc_svc = AccountsService(db_session)
    acc = acc_svc.list_accounts(user.id)[0]
    before = to_decimal(acc.current_balance)

    updated_acc, adj_tx = acc_svc.register_adjustment(
        user=user,
        account_id=acc.id,
        delta_amount=Decimal("-150000.2500"),
        reason="Comisión bancaria conciliada contra extracto",
    )
    assert to_decimal(updated_acc.current_balance) == to_decimal(before - Decimal("150000.2500"))
    assert adj_tx.tx_type == "adjustment"
    assert len(adj_tx.history) == 1

    # Todos los saldos de demo deben reconciliar exactamente con 0.0000 de diferencia
    for a in acc_svc.list_accounts(user.id):
        check = acc_svc.verify_account_integrity(user.id, a.id)
        assert check["is_balanced"] is True
        assert check["difference"] == "0.0000"
