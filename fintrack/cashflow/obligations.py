"""Gestión de obligaciones financieras: deudas, cuotas, vencimientos y calendario de pagos."""

from __future__ import annotations

import calendar
from datetime import date, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy.orm import Session

from fintrack.decimal_utils import ZERO, decimal_str, format_currency, to_decimal, validate_currency
from fintrack.models import Obligation, ObligationPayment, User
from fintrack.transactions.service import TransactionsService

VALID_OBLIGATION_TYPES = ("loan", "credit_card", "supplier", "tax", "recurring")


def _add_one_month(d: date) -> date:
    y = d.year + (1 if d.month == 12 else 0)
    m = 1 if d.month == 12 else d.month + 1
    day = min(d.day, calendar.monthrange(y, m)[1])
    return date(y, m, day)


class ObligationsService:
    """Administra obligaciones, cuotas pendientes, abonos y calendario de pagos."""

    def __init__(self, db: Session) -> None:
        self.db = db

    def create_obligation(
        self,
        *,
        user: User,
        title: str,
        creditor: str,
        obligation_type: str,
        total_amount: Decimal | str | int,
        installment_amount: Decimal | str | int,
        total_installments: int,
        due_date: date,
        interest_rate_pct: Decimal | str | int = Decimal("0"),
        currency: str | None = None,
        notes: str | None = None,
    ) -> Obligation:
        otype = obligation_type.strip().lower()
        if otype not in VALID_OBLIGATION_TYPES:
            raise ValueError(f"Tipo de obligación inválido. Válidos: {', '.join(VALID_OBLIGATION_TYPES)}")

        total_dec = to_decimal(total_amount)
        inst_dec = to_decimal(installment_amount)
        if total_dec <= ZERO or inst_dec <= ZERO:
            raise ValueError("El monto total y el valor de la cuota deben ser mayores que cero.")
        if total_installments < 1:
            raise ValueError("El número total de cuotas debe ser al menos 1.")

        ob = Obligation(
            user_id=user.id,
            title=title.strip(),
            creditor=creditor.strip(),
            obligation_type=otype,
            total_amount=total_dec,
            remaining_amount=total_dec,
            installment_amount=inst_dec,
            total_installments=total_installments,
            paid_installments=0,
            interest_rate_pct=Decimal(str(interest_rate_pct)),
            due_date=due_date,
            currency=validate_currency(currency or user.currency),
            status="overdue" if due_date < date.today() else "active",
            notes=notes,
        )
        self.db.add(ob)
        self.db.commit()
        self.db.refresh(ob)
        return ob

    def record_payment(
        self,
        *,
        user: User,
        obligation_id: int,
        amount: Decimal | str | int,
        payment_date: date | None = None,
        account_id: int | None = None,
        notes: str | None = None,
    ) -> tuple[Obligation, ObligationPayment]:
        ob = (
            self.db.query(Obligation)
            .filter(Obligation.id == obligation_id, Obligation.user_id == user.id)
            .first()
        )
        if not ob:
            raise ValueError("Obligación no encontrada.")
        if ob.status == "paid":
            raise ValueError("Esta obligación ya se encuentra pagada en su totalidad.")

        pay_amt = to_decimal(amount)
        if pay_amt <= ZERO:
            raise ValueError("El monto del pago debe ser mayor que cero.")

        pdate = payment_date or date.today()
        tx_id: int | None = None

        if account_id is not None:
            tx = TransactionsService(self.db).create_transaction(
                user=user,
                tx_type="expense",
                account_id=account_id,
                amount=pay_amt,
                tx_date=pdate,
                description=f"Pago cuota #{ob.paid_installments + 1} - {ob.title} ({ob.creditor})",
                tags=["obligation", ob.obligation_type],
                notes=notes,
            )
            tx_id = tx.id

        ob.paid_installments += 1
        new_remaining = to_decimal(to_decimal(ob.remaining_amount) - pay_amt)
        if new_remaining <= ZERO:
            ob.remaining_amount = ZERO
            ob.status = "paid"
        else:
            ob.remaining_amount = new_remaining
            ob.due_date = _add_one_month(ob.due_date)
            ob.status = "overdue" if ob.due_date < date.today() else "active"

        payment = ObligationPayment(
            obligation_id=ob.id,
            transaction_id=tx_id,
            installment_number=ob.paid_installments,
            amount=pay_amt,
            payment_date=pdate,
            notes=notes,
        )
        self.db.add(payment)
        self.db.commit()
        self.db.refresh(ob)
        self.db.refresh(payment)
        return ob, payment

    def get_payment_calendar(self, user: User, *, horizon_days: int = 60) -> dict[str, Any]:
        today = date.today()
        horizon = today + timedelta(days=horizon_days)
        obligations = (
            self.db.query(Obligation)
            .filter(Obligation.user_id == user.id)
            .order_by(Obligation.due_date.asc())
            .all()
        )

        total_debt = ZERO
        upcoming_total = ZERO
        items: list[dict[str, Any]] = []
        calendar_events: list[dict[str, Any]] = []

        for ob in obligations:
            rem = to_decimal(ob.remaining_amount)
            inst = to_decimal(ob.installment_amount)
            if ob.status != "paid":
                total_debt = to_decimal(total_debt + rem)
                if ob.due_date < today:
                    urgency = "overdue"
                elif ob.due_date <= today + timedelta(days=7):
                    urgency = "due_soon"
                else:
                    urgency = "scheduled"

                if ob.due_date <= horizon:
                    upcoming_total = to_decimal(upcoming_total + min(rem, inst))
                    calendar_events.append(
                        {
                            "obligation_id": ob.id,
                            "title": ob.title,
                            "creditor": ob.creditor,
                            "due_date": ob.due_date.isoformat(),
                            "days_until_due": (ob.due_date - today).days,
                            "urgency": urgency,
                            "next_installment_number": ob.paid_installments + 1,
                            "amount_due": decimal_str(min(rem, inst)),
                            "amount_formatted": format_currency(min(rem, inst), ob.currency),
                        }
                    )
            else:
                urgency = "paid"

            items.append(
                {
                    "id": ob.id,
                    "title": ob.title,
                    "creditor": ob.creditor,
                    "obligation_type": ob.obligation_type,
                    "total_amount": decimal_str(ob.total_amount),
                    "remaining_amount": decimal_str(rem),
                    "remaining_formatted": format_currency(rem, ob.currency),
                    "installment_amount": decimal_str(inst),
                    "installment_formatted": format_currency(inst, ob.currency),
                    "total_installments": ob.total_installments,
                    "paid_installments": ob.paid_installments,
                    "interest_rate_pct": float(ob.interest_rate_pct),
                    "due_date": ob.due_date.isoformat(),
                    "currency": ob.currency,
                    "status": "overdue" if (ob.status != "paid" and ob.due_date < today) else ob.status,
                    "urgency": urgency,
                    "notes": ob.notes,
                }
            )

        return {
            "currency": user.currency,
            "total_remaining_debt": decimal_str(total_debt),
            "total_remaining_formatted": format_currency(total_debt, user.currency),
            "upcoming_due_amount": decimal_str(upcoming_total),
            "upcoming_due_formatted": format_currency(upcoming_total, user.currency),
            "obligations": items,
            "calendar": calendar_events,
        }
