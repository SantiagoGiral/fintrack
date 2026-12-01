"""Pruebas de ingresos, gastos, transferencias atómicas, modificaciones, anulaciones y comprobantes."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy.orm import Session

from fintrack.accounts.service import AccountsService
from fintrack.cashflow.service import CashflowService
from fintrack.decimal_utils import to_decimal
from fintrack.models import User
from fintrack.transactions.service import ReceiptValidationError, TransactionsService


def test_transfer_preserves_consolidated_net_worth_and_excludes_pnl(db_session: Session) -> None:
    user = db_session.query(User).filter(User.username == "personal").first()
    assert user is not None

    acc_svc = AccountsService(db_session)
    tx_svc = TransactionsService(db_session)
    cf_svc = CashflowService(db_session)

    a1 = acc_svc.create_account(user=user, name="Banco A", account_type="bank", initial_balance=Decimal("1000000"))
    a2 = acc_svc.create_account(user=user, name="Billetera B", account_type="digital_wallet", initial_balance=Decimal("250000"))

    today = date.today()
    before_pnl = cf_svc.period_summary(user, year=today.year, month=today.month)

    tx = tx_svc.create_transaction(
        user=user,
        tx_type="transfer",
        account_id=a1.id,
        destination_account_id=a2.id,
        amount=Decimal("300000"),
        tx_date=today,
        description="Traslado a billetera digital",
    )
    db_session.refresh(a1)
    db_session.refresh(a2)

    assert to_decimal(a1.current_balance) == Decimal("700000.0000")
    assert to_decimal(a2.current_balance) == Decimal("550000.0000")
    # Patrimonio total constante: 1,000,000 + 250,000 == 700,000 + 550,000
    assert to_decimal(a1.current_balance + a2.current_balance) == Decimal("1250000.0000")

    # La transferencia NO altera ingresos ni gastos del mes
    after_pnl = cf_svc.period_summary(user, year=today.year, month=today.month)
    assert after_pnl["income"] == before_pnl["income"]
    assert after_pnl["expenses"] == before_pnl["expenses"]

    # No permite transferencia a la misma cuenta
    with pytest.raises(ValueError):
        tx_svc.create_transaction(
            user=user,
            tx_type="transfer",
            account_id=a1.id,
            destination_account_id=a1.id,
            amount=Decimal("10000"),
            tx_date=today,
            description="Transferencia inválida",
        )

    # Anular transferencia revierte ambos saldos exactamente
    tx_svc.void_transaction(user=user, transaction_id=tx.id, reason="Transferencia duplicada")
    db_session.refresh(a1)
    db_session.refresh(a2)
    assert to_decimal(a1.current_balance) == Decimal("1000000.0000")
    assert to_decimal(a2.current_balance) == Decimal("250000.0000")


def test_transaction_update_recomputes_balance_and_logs_history_and_receipt(db_session: Session) -> None:
    user = db_session.query(User).filter(User.username == "personal").first()
    assert user is not None

    acc_svc = AccountsService(db_session)
    tx_svc = TransactionsService(db_session)

    acc = acc_svc.list_accounts(user.id)[0]
    start_bal = to_decimal(acc.current_balance)

    tx = tx_svc.create_transaction(
        user=user,
        tx_type="expense",
        account_id=acc.id,
        amount=Decimal("120000"),
        tx_date=date.today(),
        description="Compra insumos",
        tags=["oficina", "insumos"],
    )
    db_session.refresh(acc)
    assert to_decimal(acc.current_balance) == to_decimal(start_bal - Decimal("120000"))

    # Editar el monto de 120,000 a 175,500 debe actualizar saldo exactamente (-55,500 adicionales)
    tx_svc.update_transaction(
        user=user,
        transaction_id=tx.id,
        amount=Decimal("175500"),
        reason="Ajuste según factura electrónica final",
    )
    db_session.refresh(acc)
    db_session.refresh(tx)
    assert to_decimal(acc.current_balance) == to_decimal(start_bal - Decimal("175500"))
    assert len(tx.history) == 2
    assert tx.history[1].action == "updated"
    assert tx.history[1].previous_values["amount"] == "120000.0000"
    assert tx.history[1].new_values["amount"] == "175500.0000"

    # Adjuntar comprobante válido vs inválido
    tx = tx_svc.attach_receipt(user=user, transaction_id=tx.id, filename="factura_001.pdf", content=b"%PDF-1.4 test")
    assert tx.receipt_filename == "factura_001.pdf"

    with pytest.raises(ReceiptValidationError):
        tx_svc.attach_receipt(user=user, transaction_id=tx.id, filename="../malicioso.exe", content=b"MZbad")
