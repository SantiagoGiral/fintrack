"""Motor transaccional atómico: ingresos, gastos, transferencias, comprobantes e historial."""

from __future__ import annotations

import re
import uuid
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any

from sqlalchemy.orm import Session

from fintrack.config import get_settings
from fintrack.decimal_utils import ZERO, decimal_str, to_decimal
from fintrack.models import Account, Category, Transaction, TransactionHistory, User

VALID_TX_TYPES = ("income", "expense", "transfer")
ALLOWED_RECEIPT_EXTS = {".pdf", ".png", ".jpg", ".jpeg", ".webp", ".txt"}
SAFE_FILENAME_RE = re.compile(r"^[A-Za-z0-9._-]+$")


class ReceiptValidationError(ValueError):
    """Error de validación al adjuntar un comprobante financiero."""


class TransactionsService:
    """Ejecuta operaciones financieras garantizando consistencia atómica en saldos e historial."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def _apply_balance_effect(self, tx: Transaction, *, reverse: bool = False) -> None:
        """Aplica o revierte el efecto exacto Decimal sobre la(s) cuenta(s) involucrada(s)."""
        sign = Decimal("-1") if reverse else Decimal("1")
        amt = to_decimal(tx.amount)

        src = self.db.query(Account).filter(Account.id == tx.account_id).first()
        if not src:
            raise ValueError("Cuenta origen no encontrada.")

        if tx.tx_type == "income":
            src.current_balance = to_decimal(to_decimal(src.current_balance) + sign * amt)
        elif tx.tx_type == "expense":
            src.current_balance = to_decimal(to_decimal(src.current_balance) - sign * amt)
        elif tx.tx_type == "adjustment":
            src.current_balance = to_decimal(to_decimal(src.current_balance) + sign * amt)
        elif tx.tx_type == "transfer":
            dst = self.db.query(Account).filter(Account.id == tx.destination_account_id).first()
            if not dst:
                raise ValueError("Cuenta destino no encontrada.")
            src.current_balance = to_decimal(to_decimal(src.current_balance) - sign * amt)
            dst.current_balance = to_decimal(to_decimal(dst.current_balance) + sign * amt)

    def _snapshot(self, tx: Transaction) -> dict[str, Any]:
        return {
            "tx_type": tx.tx_type,
            "account_id": tx.account_id,
            "destination_account_id": tx.destination_account_id,
            "category_id": tx.category_id,
            "amount": decimal_str(tx.amount),
            "tx_date": tx.tx_date.isoformat(),
            "description": tx.description,
            "tags": list(tx.tags or []),
            "is_voided": tx.is_voided,
        }

    def create_transaction(
        self,
        *,
        user: User,
        tx_type: str,
        account_id: int,
        amount: Decimal | str | int,
        tx_date: date,
        description: str,
        category_id: int | None = None,
        destination_account_id: int | None = None,
        tags: list[str] | None = None,
        notes: str | None = None,
    ) -> Transaction:
        ttype = tx_type.strip().lower()
        if ttype not in VALID_TX_TYPES:
            raise ValueError(f"Tipo de transacción inválido. Válidos: {', '.join(VALID_TX_TYPES)}")

        amt = to_decimal(amount)
        if amt <= ZERO:
            raise ValueError("El monto de la transacción debe ser estrictamente mayor que cero.")

        src = (
            self.db.query(Account)
            .filter(Account.id == account_id, Account.user_id == user.id, Account.is_active.is_(True))
            .first()
        )
        if not src:
            raise ValueError("Cuenta origen no encontrada o inactiva.")

        dst: Account | None = None
        if ttype == "transfer":
            if not destination_account_id:
                raise ValueError("Una transferencia requiere cuenta destino.")
            if destination_account_id == account_id:
                raise ValueError("La cuenta origen y destino no pueden ser la misma.")
            dst = (
                self.db.query(Account)
                .filter(
                    Account.id == destination_account_id,
                    Account.user_id == user.id,
                    Account.is_active.is_(True),
                )
                .first()
            )
            if not dst:
                raise ValueError("Cuenta destino no encontrada o no pertenece al usuario.")
            if dst.currency != src.currency:
                raise ValueError(
                    f"Las transferencias directas requieren igual moneda ({src.currency} vs {dst.currency})."
                )
            category_id = None  # Las transferencias internas no son ingreso ni gasto por categoría
        elif category_id is not None:
            cat = (
                self.db.query(Category)
                .filter(Category.id == category_id, Category.user_id == user.id)
                .first()
            )
            if not cat:
                raise ValueError("Categoría no encontrada.")
            if cat.kind != ttype:
                raise ValueError(
                    f"La categoría '{cat.name}' es de tipo '{cat.kind}' y no coincide con '{ttype}'."
                )

        clean_tags = sorted({t.strip().lower() for t in (tags or []) if t and t.strip()})[:15]
        tx = Transaction(
            user_id=user.id,
            account_id=src.id,
            destination_account_id=dst.id if dst else None,
            category_id=category_id,
            tx_type=ttype,
            amount=amt,
            currency=src.currency,
            tx_date=tx_date,
            description=description.strip(),
            tags=clean_tags,
            notes=notes.strip() if notes else None,
            is_voided=False,
        )
        self.db.add(tx)
        self.db.flush()

        self._apply_balance_effect(tx, reverse=False)
        self.db.add(
            TransactionHistory(
                transaction_id=tx.id,
                actor_id=user.id,
                action="created",
                previous_values={},
                new_values=self._snapshot(tx),
                reason="Registro inicial de transacción",
            )
        )
        self.db.commit()
        self.db.refresh(tx)
        return tx

    def update_transaction(
        self,
        *,
        user: User,
        transaction_id: int,
        amount: Decimal | str | int | None = None,
        tx_date: date | None = None,
        description: str | None = None,
        category_id: int | None = None,
        tags: list[str] | None = None,
        notes: str | None = None,
        reason: str = "Actualización de transacción",
    ) -> Transaction:
        tx = (
            self.db.query(Transaction)
            .filter(Transaction.id == transaction_id, Transaction.user_id == user.id)
            .first()
        )
        if not tx:
            raise ValueError("Transacción no encontrada.")
        if tx.is_voided:
            raise ValueError("No se puede modificar una transacción anulada.")
        if tx.tx_type == "adjustment":
            raise ValueError("Los ajustes contables son inmutables; registre un nuevo ajuste compensatorio.")

        prev_snapshot = self._snapshot(tx)

        # 1. Revertir efecto anterior
        self._apply_balance_effect(tx, reverse=True)

        # 2. Aplicar nuevos valores validados
        if amount is not None:
            new_amt = to_decimal(amount)
            if new_amt <= ZERO:
                self._apply_balance_effect(tx, reverse=False)
                raise ValueError("El monto debe ser estrictamente mayor que cero.")
            tx.amount = new_amt

        if tx_date is not None:
            tx.tx_date = tx_date
        if description is not None:
            tx.description = description.strip()
        if category_id is not None and tx.tx_type in ("income", "expense"):
            cat = self.db.query(Category).filter(Category.id == category_id, Category.user_id == user.id).first()
            if not cat or cat.kind != tx.tx_type:
                self._apply_balance_effect(tx, reverse=False)
                raise ValueError("Categoría inválida para el tipo de transacción.")
            tx.category_id = category_id
        if tags is not None:
            tx.tags = sorted({t.strip().lower() for t in tags if t and t.strip()})[:15]
        if notes is not None:
            tx.notes = notes.strip() or None

        # 3. Aplicar nuevo efecto exacto
        self._apply_balance_effect(tx, reverse=False)

        self.db.add(
            TransactionHistory(
                transaction_id=tx.id,
                actor_id=user.id,
                action="updated",
                previous_values=prev_snapshot,
                new_values=self._snapshot(tx),
                reason=reason.strip() or "Actualización de transacción",
            )
        )
        self.db.commit()
        self.db.refresh(tx)
        return tx

    def void_transaction(self, *, user: User, transaction_id: int, reason: str) -> Transaction:
        """Anula una transacción revirtiendo su saldo exacto y preservando trazabilidad contable."""
        tx = (
            self.db.query(Transaction)
            .filter(Transaction.id == transaction_id, Transaction.user_id == user.id)
            .first()
        )
        if not tx:
            raise ValueError("Transacción no encontrada.")
        if tx.is_voided:
            raise ValueError("La transacción ya se encuentra anulada.")

        prev_snapshot = self._snapshot(tx)
        self._apply_balance_effect(tx, reverse=True)
        tx.is_voided = True

        self.db.add(
            TransactionHistory(
                transaction_id=tx.id,
                actor_id=user.id,
                action="voided",
                previous_values=prev_snapshot,
                new_values=self._snapshot(tx),
                reason=reason.strip() or "Anulación solicitada por el usuario",
            )
        )
        self.db.commit()
        self.db.refresh(tx)
        return tx

    def attach_receipt(
        self,
        *,
        user: User,
        transaction_id: int,
        filename: str,
        content: bytes,
    ) -> Transaction:
        tx = (
            self.db.query(Transaction)
            .filter(Transaction.id == transaction_id, Transaction.user_id == user.id)
            .first()
        )
        if not tx:
            raise ValueError("Transacción no encontrada.")

        if not filename or "/" in filename or "\\" in filename or ".." in filename:
            raise ReceiptValidationError("Nombre de archivo de comprobante inválido.")
        clean_name = Path(filename).name
        if not SAFE_FILENAME_RE.match(clean_name):
            raise ReceiptValidationError("El nombre del comprobante contiene caracteres no permitidos.")
        ext = Path(clean_name).suffix.lower()
        if ext not in ALLOWED_RECEIPT_EXTS:
            raise ReceiptValidationError(
                f"Formato '{ext}' no permitido. Permitidos: {', '.join(sorted(ALLOWED_RECEIPT_EXTS))}."
            )
        cfg = get_settings()
        if not content or len(content) > cfg.max_receipt_bytes:
            raise ReceiptValidationError(f"El comprobante debe ser no vacío y menor a {cfg.max_receipt_mb} MB.")

        user_dir = Path(cfg.receipts_dir) / str(user.id)
        user_dir.mkdir(parents=True, exist_ok=True)
        stored_name = f"tx_{tx.id}_{uuid.uuid4().hex[:8]}{ext}"
        stored_path = user_dir / stored_name
        stored_path.write_bytes(content)

        prev_file = tx.receipt_filename
        tx.receipt_filename = clean_name
        tx.receipt_path = str(stored_path)

        self.db.add(
            TransactionHistory(
                transaction_id=tx.id,
                actor_id=user.id,
                action="receipt_attached",
                previous_values={"receipt_filename": prev_file},
                new_values={"receipt_filename": clean_name},
                reason="Comprobante adjuntado",
            )
        )
        self.db.commit()
        self.db.refresh(tx)
        return tx

    def list_transactions(
        self,
        user_id: int,
        *,
        tx_type: str | None = None,
        account_id: int | None = None,
        category_id: int | None = None,
        start_date: date | None = None,
        end_date: date | None = None,
        tag: str | None = None,
        search: str | None = None,
        include_voided: bool = False,
        limit: int = 200,
    ) -> list[Transaction]:
        q = self.db.query(Transaction).filter(Transaction.user_id == user_id)
        if not include_voided:
            q = q.filter(Transaction.is_voided.is_(False))
        if tx_type:
            q = q.filter(Transaction.tx_type == tx_type)
        if account_id:
            q = q.filter(
                (Transaction.account_id == account_id) | (Transaction.destination_account_id == account_id)
            )
        if category_id:
            q = q.filter(Transaction.category_id == category_id)
        if start_date:
            q = q.filter(Transaction.tx_date >= start_date)
        if end_date:
            q = q.filter(Transaction.tx_date <= end_date)

        rows = q.order_by(Transaction.tx_date.desc(), Transaction.id.desc()).limit(min(1000, max(1, limit))).all()
        if tag:
            needle = tag.strip().lower()
            rows = [r for r in rows if needle in [str(t).lower() for t in (r.tags or [])]]
        if search:
            s = search.strip().lower()
            rows = [r for r in rows if s in r.description.lower() or s in (r.notes or "").lower()]
        return rows
