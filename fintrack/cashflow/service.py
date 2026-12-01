"""Motor de Flujo de Caja exacto (entradas, salidas, saldo acumulado y comparación de periodos)."""

from __future__ import annotations

import calendar
from collections import defaultdict
from datetime import date
from decimal import Decimal, ROUND_HALF_EVEN
from typing import Any

from sqlalchemy.orm import Session

from fintrack.decimal_utils import ZERO, decimal_str, format_currency, to_decimal
from fintrack.models import Account, Transaction, User


def _shift_month(year: int, month: int, delta_months: int) -> tuple[int, int]:
    total = (year * 12 + (month - 1)) + delta_months
    return total // 12, (total % 12) + 1


def _pct_change(current: Decimal, previous: Decimal) -> float | None:
    if previous == ZERO:
        return None if current == ZERO else 100.0
    delta = ((current - previous) / abs(previous)) * Decimal("100")
    return float(delta.quantize(Decimal("0.01"), rounding=ROUND_HALF_EVEN))


class CashflowService:
    """Calcula entradas, salidas, ahorro, saldo acumulado y comparativas entre periodos."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def monthly_cashflow(
        self,
        user: User,
        *,
        months: int = 6,
        reference_date: date | None = None,
    ) -> dict[str, Any]:
        ref = reference_date or date.today()
        start_y, start_m = _shift_month(ref.year, ref.month, -(months - 1))
        period_start = date(start_y, start_m, 1)
        last_day = calendar.monthrange(ref.year, ref.month)[1]
        period_end = date(ref.year, ref.month, last_day)

        accounts = self.db.query(Account).filter(Account.user_id == user.id, Account.is_active.is_(True)).all()
        base_initial = sum((to_decimal(a.initial_balance) for a in accounts), ZERO)

        # Calcular saldo de apertura acumulado hasta el día anterior a period_start
        prior_txs = (
            self.db.query(Transaction)
            .filter(
                Transaction.user_id == user.id,
                Transaction.is_voided.is_(False),
                Transaction.tx_date < period_start,
            )
            .all()
        )
        opening_balance = base_initial
        for tx in prior_txs:
            amt = to_decimal(tx.amount)
            if tx.tx_type == "income":
                opening_balance += amt
            elif tx.tx_type == "expense":
                opening_balance -= amt
            elif tx.tx_type == "adjustment":
                opening_balance += amt
        opening_balance = to_decimal(opening_balance)

        period_txs = (
            self.db.query(Transaction)
            .filter(
                Transaction.user_id == user.id,
                Transaction.is_voided.is_(False),
                Transaction.tx_date >= period_start,
                Transaction.tx_date <= period_end,
            )
            .order_by(Transaction.tx_date.asc())
            .all()
        )

        inflows_by_ym: dict[str, Decimal] = defaultdict(lambda: ZERO)
        outflows_by_ym: dict[str, Decimal] = defaultdict(lambda: ZERO)
        adjustments_by_ym: dict[str, Decimal] = defaultdict(lambda: ZERO)

        for tx in period_txs:
            ym = f"{tx.tx_date.year:04d}-{tx.tx_date.month:02d}"
            amt = to_decimal(tx.amount)
            if tx.tx_type == "income":
                inflows_by_ym[ym] = to_decimal(inflows_by_ym[ym] + amt)
            elif tx.tx_type == "expense":
                outflows_by_ym[ym] = to_decimal(outflows_by_ym[ym] + amt)
            elif tx.tx_type == "adjustment":
                adjustments_by_ym[ym] = to_decimal(adjustments_by_ym[ym] + amt)
            # Transferencias internas no alteran el flujo neto consolidado

        series: list[dict[str, Any]] = []
        running_balance = opening_balance
        total_in = ZERO
        total_out = ZERO

        for i in range(months):
            y, m = _shift_month(start_y, start_m, i)
            ym = f"{y:04d}-{m:02d}"
            inflow = inflows_by_ym[ym]
            outflow = outflows_by_ym[ym]
            adj = adjustments_by_ym[ym]
            net = to_decimal(inflow - outflow)
            running_balance = to_decimal(running_balance + net + adj)

            total_in = to_decimal(total_in + inflow)
            total_out = to_decimal(total_out + outflow)

            savings_rate = (
                float(((net / inflow) * Decimal("100")).quantize(Decimal("0.01"), rounding=ROUND_HALF_EVEN))
                if inflow > ZERO
                else 0.0
            )
            series.append(
                {
                    "period": ym,
                    "year": y,
                    "month": m,
                    "inflows": decimal_str(inflow),
                    "outflows": decimal_str(outflow),
                    "adjustments": decimal_str(adj),
                    "net_cashflow": decimal_str(net),
                    "cumulative_balance": decimal_str(running_balance),
                    "savings_rate_pct": savings_rate,
                    "inflows_formatted": format_currency(inflow, user.currency),
                    "outflows_formatted": format_currency(outflow, user.currency),
                    "net_formatted": format_currency(net, user.currency),
                    "cumulative_formatted": format_currency(running_balance, user.currency),
                }
            )

        net_total = to_decimal(total_in - total_out)
        return {
            "currency": user.currency,
            "opening_balance": decimal_str(opening_balance),
            "closing_balance": decimal_str(running_balance),
            "total_inflows": decimal_str(total_in),
            "total_outflows": decimal_str(total_out),
            "total_net_cashflow": decimal_str(net_total),
            "series": series,
        }

    def period_summary(self, user: User, *, year: int, month: int) -> dict[str, Any]:
        """Resumen exacto de ingresos, gastos, ahorro y categorías para un mes específico."""
        last_day = calendar.monthrange(year, month)[1]
        start_d = date(year, month, 1)
        end_d = date(year, month, last_day)

        txs = (
            self.db.query(Transaction)
            .filter(
                Transaction.user_id == user.id,
                Transaction.is_voided.is_(False),
                Transaction.tx_date >= start_d,
                Transaction.tx_date <= end_d,
            )
            .all()
        )

        income = ZERO
        expenses = ZERO
        expense_by_cat: dict[str, Decimal] = defaultdict(lambda: ZERO)
        income_by_cat: dict[str, Decimal] = defaultdict(lambda: ZERO)

        for tx in txs:
            amt = to_decimal(tx.amount)
            cat_name = tx.category.name if tx.category else "Sin categoría"
            if tx.tx_type == "income":
                income = to_decimal(income + amt)
                income_by_cat[cat_name] = to_decimal(income_by_cat[cat_name] + amt)
            elif tx.tx_type == "expense":
                expenses = to_decimal(expenses + amt)
                expense_by_cat[cat_name] = to_decimal(expense_by_cat[cat_name] + amt)

        savings = to_decimal(income - expenses)
        savings_rate = (
            float(((savings / income) * Decimal("100")).quantize(Decimal("0.01"), rounding=ROUND_HALF_EVEN))
            if income > ZERO
            else 0.0
        )

        top_expenses = sorted(expense_by_cat.items(), key=lambda kv: kv[1], reverse=True)
        return {
            "period": f"{year:04d}-{month:02d}",
            "currency": user.currency,
            "income": decimal_str(income),
            "expenses": decimal_str(expenses),
            "savings": decimal_str(savings),
            "savings_rate_pct": savings_rate,
            "income_formatted": format_currency(income, user.currency),
            "expenses_formatted": format_currency(expenses, user.currency),
            "savings_formatted": format_currency(savings, user.currency),
            "transaction_count": len(txs),
            "top_expense_categories": [
                {
                    "category": name,
                    "amount": decimal_str(val),
                    "formatted": format_currency(val, user.currency),
                    "share_pct": float(
                        ((val / expenses) * Decimal("100")).quantize(Decimal("0.01"), rounding=ROUND_HALF_EVEN)
                    )
                    if expenses > ZERO
                    else 0.0,
                }
                for name, val in top_expenses
            ],
            "income_categories": [
                {"category": name, "amount": decimal_str(val), "formatted": format_currency(val, user.currency)}
                for name, val in sorted(income_by_cat.items(), key=lambda kv: kv[1], reverse=True)
            ],
        }

    def compare_periods(
        self,
        user: User,
        *,
        year_a: int,
        month_a: int,
        year_b: int,
        month_b: int,
    ) -> dict[str, Any]:
        """Compara dos periodos mensuales (periodo A vs periodo B anterior)."""
        cur = self.period_summary(user, year=year_a, month=month_a)
        prev = self.period_summary(user, year=year_b, month=month_b)

        inc_a, inc_b = to_decimal(cur["income"]), to_decimal(prev["income"])
        exp_a, exp_b = to_decimal(cur["expenses"]), to_decimal(prev["expenses"])
        sav_a, sav_b = to_decimal(cur["savings"]), to_decimal(prev["savings"])

        return {
            "current_period": cur,
            "previous_period": prev,
            "deltas": {
                "income_diff": decimal_str(inc_a - inc_b),
                "income_pct": _pct_change(inc_a, inc_b),
                "expenses_diff": decimal_str(exp_a - exp_b),
                "expenses_pct": _pct_change(exp_a, exp_b),
                "savings_diff": decimal_str(sav_a - sav_b),
                "savings_pct": _pct_change(sav_a, sav_b),
            },
        }
