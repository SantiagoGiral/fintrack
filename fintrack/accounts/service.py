"""Lógica de negocio para cuentas bancarias, efectivo, billeteras digitales y ajustes auditados."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any

from sqlalchemy.orm import Session

from fintrack.decimal_utils import ZERO, decimal_str, format_currency, to_decimal, validate_currency
from fintrack.models import Account, Transaction, TransactionHistory, User

VALID_ACCOUNT_TYPES = ("bank", "cash", "digital_wallet")


class AccountsService:
    """Gestiona cuentas con aislamiento estricto por usuario y precisión Decimal exacta."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def list_accounts(self, user_id: int, *, include_inactive: bool = False) -> list[Account]:
        q = self.db.query(Account).filter(Account.user_id == user_id)
        if not include_inactive:
            q = q.filter(Account.is_active.is_(True))
        return q.order_by(Account.id.asc()).all()

    def get_account(self, user_id: int, account_id: int) -> Account | None:
        return (
            self.db.query(Account)
            .filter(Account.id == account_id, Account.user_id == user_id)
            .first()
        )

    def create_account(
        self,
        *,
        user: User,
        name: str,
        account_type: str,
        initial_balance: Decimal | str | int = ZERO,
        currency: str | None = None,
        institution: str | None = None,
    ) -> Account:
        atype = account_type.strip().lower()
        if atype not in VALID_ACCOUNT_TYPES:
            raise ValueError(f"Tipo de cuenta inválido. Válidos: {', '.join(VALID_ACCOUNT_TYPES)}")
        curr = validate_currency(currency or user.currency)
        init_bal = to_decimal(initial_balance)

        account = Account(
            user_id=user.id,
            name=name.strip(),
            account_type=atype,
            institution=institution.strip() if institution else None,
            currency=curr,
            initial_balance=init_bal,
            current_balance=init_bal,
            is_active=True,
        )
        self.db.add(account)
        self.db.commit()
        self.db.refresh(account)
        return account

    def update_account(
        self,
        *,
        user: User,
        account_id: int,
        name: str | None = None,
        institution: str | None = None,
        is_active: bool | None = None,
    ) -> Account:
        account = self.get_account(user.id, account_id)
        if not account:
            raise ValueError("Cuenta no encontrada.")
        if name is not None:
            account.name = name.strip()
        if institution is not None:
            account.institution = institution.strip() or None
        if is_active is not None:
            account.is_active = is_active
        self.db.commit()
        self.db.refresh(account)
        return account

    def register_adjustment(
        self,
        *,
        user: User,
        account_id: int,
        delta_amount: Decimal | str | int,
        reason: str,
        tx_date: date | None = None,
    ) -> tuple[Account, Transaction]:
        """Registra un ajuste contable explícito (positivo o negativo) con trazabilidad completa."""
        account = self.get_account(user.id, account_id)
        if not account:
            raise ValueError("Cuenta no encontrada.")
        delta = to_decimal(delta_amount)
        if delta == ZERO:
            raise ValueError("El monto del ajuste debe ser distinto de cero.")
        if not reason or len(reason.strip()) < 3:
            raise ValueError("Todo ajuste contable requiere un motivo descriptivo.")

        prev_balance = to_decimal(account.current_balance)
        new_balance = to_decimal(prev_balance + delta)
        account.current_balance = new_balance

        tx = Transaction(
            user_id=user.id,
            account_id=account.id,
            tx_type="adjustment",
            amount=delta,
            currency=account.currency,
            tx_date=tx_date or date.today(),
            description=f"Ajuste contable: {reason.strip()}",
            tags=["adjustment"],
            notes=reason.strip(),
            is_voided=False,
        )
        self.db.add(tx)
        self.db.flush()

        self.db.add(
            TransactionHistory(
                transaction_id=tx.id,
                actor_id=user.id,
                action="adjustment",
                previous_values={"account_balance": decimal_str(prev_balance)},
                new_values={"account_balance": decimal_str(new_balance), "delta": decimal_str(delta)},
                reason=reason.strip(),
            )
        )
        self.db.commit()
        self.db.refresh(account)
        self.db.refresh(tx)
        return account, tx

    def verify_account_integrity(self, user_id: int, account_id: int) -> dict[str, Any]:
        """Recalcula el saldo exacto desde el libro mayor y verifica cero diferencias contables."""
        account = self.get_account(user_id, account_id)
        if not account:
            raise ValueError("Cuenta no encontrada.")

        computed = to_decimal(account.initial_balance)
        txs = (
            self.db.query(Transaction)
            .filter(
                Transaction.user_id == user_id,
                Transaction.is_voided.is_(False),
                (Transaction.account_id == account_id) | (Transaction.destination_account_id == account_id),
            )
            .order_by(Transaction.tx_date.asc(), Transaction.id.asc())
            .all()
        )

        for tx in txs:
            amt = to_decimal(tx.amount)
            if tx.tx_type == "income" and tx.account_id == account_id:
                computed += amt
            elif tx.tx_type == "expense" and tx.account_id == account_id:
                computed -= amt
            elif tx.tx_type == "adjustment" and tx.account_id == account_id:
                computed += amt
            elif tx.tx_type == "transfer":
                if tx.account_id == account_id:
                    computed -= amt
                if tx.destination_account_id == account_id:
                    computed += amt

        stored = to_decimal(account.current_balance)
        diff = to_decimal(stored - computed)
        return {
            "account_id": account.id,
            "account_name": account.name,
            "currency": account.currency,
            "initial_balance": decimal_str(account.initial_balance),
            "stored_balance": decimal_str(stored),
            "recomputed_balance": decimal_str(computed),
            "difference": decimal_str(diff),
            "is_balanced": diff == ZERO,
            "transactions_audited": len(txs),
        }

    def total_balance_by_currency(self, user_id: int) -> dict[str, dict[str, str]]:
        accounts = self.list_accounts(user_id)
        totals: dict[str, Decimal] = {}
        for acc in accounts:
            totals[acc.currency] = to_decimal(totals.get(acc.currency, ZERO) + to_decimal(acc.current_balance))
        return {
            curr: {"amount": decimal_str(val), "formatted": format_currency(val, curr)}
            for curr, val in totals.items()
        }
