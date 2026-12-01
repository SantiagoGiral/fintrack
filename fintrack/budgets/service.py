"""Gestión de presupuestos mensuales, límites por categoría y seguimiento exacto Decimal."""

from __future__ import annotations

import calendar
from datetime import date
from decimal import Decimal, ROUND_HALF_EVEN
from typing import Any

from sqlalchemy.orm import Session

from fintrack.decimal_utils import ZERO, decimal_str, format_currency, to_decimal
from fintrack.models import Budget, Category, Transaction, User


class BudgetsService:
    """Calcula ejecución presupuestal y genera alertas por umbral o exceso de gasto."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def upsert_budget(
        self,
        *,
        user: User,
        year: int,
        month: int,
        limit_amount: Decimal | str | int,
        category_id: int | None = None,
        alert_threshold_pct: Decimal | str | int = Decimal("80.00"),
        notes: str | None = None,
    ) -> Budget:
        if not (1 <= month <= 12):
            raise ValueError("El mes debe estar entre 1 y 12.")
        limit_dec = to_decimal(limit_amount)
        if limit_dec <= ZERO:
            raise ValueError("El límite presupuestal debe ser mayor que cero.")

        threshold = Decimal(str(alert_threshold_pct)).quantize(Decimal("0.01"), rounding=ROUND_HALF_EVEN)
        if not (Decimal("1") <= threshold <= Decimal("100")):
            raise ValueError("El umbral de alerta debe estar entre 1% y 100%.")

        if category_id is not None:
            cat = (
                self.db.query(Category)
                .filter(Category.id == category_id, Category.user_id == user.id)
                .first()
            )
            if not cat:
                raise ValueError("Categoría no encontrada.")
            if cat.kind != "expense":
                raise ValueError("Los presupuestos por categoría aplican únicamente a categorías de gasto.")

        existing = (
            self.db.query(Budget)
            .filter(
                Budget.user_id == user.id,
                Budget.year == year,
                Budget.month == month,
                Budget.category_id.is_(None) if category_id is None else Budget.category_id == category_id,
            )
            .first()
        )

        if existing:
            existing.limit_amount = limit_dec
            existing.alert_threshold_pct = threshold
            existing.notes = notes
            self.db.commit()
            self.db.refresh(existing)
            return existing

        budget = Budget(
            user_id=user.id,
            category_id=category_id,
            year=year,
            month=month,
            limit_amount=limit_dec,
            alert_threshold_pct=threshold,
            notes=notes,
        )
        self.db.add(budget)
        self.db.commit()
        self.db.refresh(budget)
        return budget

    def get_budget_status(self, user: User, *, year: int, month: int) -> dict[str, Any]:
        """Evalúa todos los presupuestos del periodo y genera alertas exactas."""
        last_day = calendar.monthrange(year, month)[1]
        start_d = date(year, month, 1)
        end_d = date(year, month, last_day)

        budgets = (
            self.db.query(Budget)
            .filter(Budget.user_id == user.id, Budget.year == year, Budget.month == month)
            .order_by(Budget.category_id.asc().nullsfirst())
            .all()
        )

        expenses = (
            self.db.query(Transaction)
            .filter(
                Transaction.user_id == user.id,
                Transaction.tx_type == "expense",
                Transaction.is_voided.is_(False),
                Transaction.tx_date >= start_d,
                Transaction.tx_date <= end_d,
            )
            .all()
        )

        total_spent = ZERO
        spent_by_cat: dict[int, Decimal] = {}
        for tx in expenses:
            amt = to_decimal(tx.amount)
            total_spent = to_decimal(total_spent + amt)
            if tx.category_id is not None:
                spent_by_cat[tx.category_id] = to_decimal(spent_by_cat.get(tx.category_id, ZERO) + amt)

        items: list[dict[str, Any]] = []
        alerts: list[dict[str, Any]] = []

        for b in budgets:
            limit_val = to_decimal(b.limit_amount)
            spent_val = total_spent if b.category_id is None else spent_by_cat.get(b.category_id, ZERO)
            remaining = to_decimal(limit_val - spent_val)
            pct = (
                ((spent_val / limit_val) * Decimal("100")).quantize(Decimal("0.01"), rounding=ROUND_HALF_EVEN)
                if limit_val > ZERO
                else Decimal("0.00")
            )
            threshold = Decimal(str(b.alert_threshold_pct))

            if spent_val > limit_val:
                status = "exceeded"
            elif pct >= threshold:
                status = "warning"
            else:
                status = "ok"

            cat_name = b.category.name if b.category else "Presupuesto Global Mensual"
            item = {
                "id": b.id,
                "year": b.year,
                "month": b.month,
                "category_id": b.category_id,
                "category_name": cat_name,
                "limit_amount": decimal_str(limit_val),
                "limit_formatted": format_currency(limit_val, user.currency),
                "spent_amount": decimal_str(spent_val),
                "spent_formatted": format_currency(spent_val, user.currency),
                "remaining_amount": decimal_str(remaining),
                "remaining_formatted": format_currency(remaining, user.currency),
                "execution_pct": float(pct),
                "alert_threshold_pct": float(threshold),
                "status": status,
                "notes": b.notes,
            }
            items.append(item)

            if status == "exceeded":
                over = to_decimal(spent_val - limit_val)
                alerts.append(
                    {
                        "budget_id": b.id,
                        "severity": "critical",
                        "category": cat_name,
                        "message": (
                            f"Presupuesto excedido en '{cat_name}': gastado {format_currency(spent_val, user.currency)} "
                            f"sobre límite de {format_currency(limit_val, user.currency)} "
                            f"(exceso de {format_currency(over, user.currency)}, {pct}%)."
                        ),
                    }
                )
            elif status == "warning":
                alerts.append(
                    {
                        "budget_id": b.id,
                        "severity": "warning",
                        "category": cat_name,
                        "message": (
                            f"Alerta de consumo en '{cat_name}': ejecución del {pct}% "
                            f"(umbral configurado: {threshold}%)."
                        ),
                    }
                )

        return {
            "period": f"{year:04d}-{month:02d}",
            "currency": user.currency,
            "total_expenses_period": decimal_str(total_spent),
            "total_expenses_formatted": format_currency(total_spent, user.currency),
            "budgets": items,
            "alerts": alerts,
            "exceeded_count": sum(1 for i in items if i["status"] == "exceeded"),
            "warning_count": sum(1 for i in items if i["status"] == "warning"),
        }
