"""Asistente Financiero Inteligente con consulta real por usuario y respeto estricto de permisos."""

from __future__ import annotations

import unicodedata
from datetime import date
from typing import Any

from sqlalchemy.orm import Session

from fintrack.accounts.service import AccountsService
from fintrack.analytics.intelligence import FinancialIntelligenceService
from fintrack.authentication.security import has_permission
from fintrack.budgets.service import BudgetsService
from fintrack.cashflow.obligations import ObligationsService
from fintrack.cashflow.service import CashflowService, _shift_month
from fintrack.decimal_utils import ZERO, format_currency, to_decimal
from fintrack.models import User

SUGGESTED_QUESTIONS = [
    "¿Cuánto gasté este mes?",
    "¿Cuál es mi categoría de mayor gasto?",
    "¿Cuánto puedo ahorrar?",
    "¿Cómo cambió mi flujo de caja?",
    "¿Estoy cumpliendo mi presupuesto?",
    "¿Qué deudas o vencimientos tengo próximos?",
    "¿Cómo se proyecta mi flujo de caja?",
]


def _normalize_text(text: str) -> str:
    nfkd = unicodedata.normalize("NFKD", text.lower())
    return "".join(ch for ch in nfkd if not unicodedata.combining(ch))


class FinancialAssistantService:
    """Responde preguntas financieras en lenguaje natural usando exclusivamente datos reales del usuario."""

    def __init__(self, db: Session) -> None:
        self.db = db
        self.accounts_svc = AccountsService(db)
        self.cashflow_svc = CashflowService(db)
        self.budgets_svc = BudgetsService(db)
        self.obligations_svc = ObligationsService(db)
        self.intel_svc = FinancialIntelligenceService(db)

    def answer_question(
        self,
        user: User,
        question: str,
        *,
        reference_date: date | None = None,
    ) -> dict[str, Any]:
        if not has_permission(user.role, "assistant:ask"):
            raise PermissionError("Tu rol no tiene permiso para consultar el asistente financiero.")

        ref = reference_date or date.today()
        prev_y, prev_m = _shift_month(ref.year, ref.month, -1)
        norm = _normalize_text(question)

        # 1. ¿Estoy cumpliendo mi presupuesto?
        if any(k in norm for k in ("presupuesto", "limite", "exceso", "cumpliendo")):
            if not has_permission(user.role, "budgets:read"):
                raise PermissionError("Permiso 'budgets:read' requerido para consultar presupuestos.")
            b_status = self.budgets_svc.get_budget_status(user, year=ref.year, month=ref.month)
            if not b_status["budgets"]:
                answer = (
                    f"Aún no tienes presupuestos configurados para {b_status['period']}. "
                    f"Hasta ahora has gastado {b_status['total_expenses_formatted']} en el mes."
                )
            elif b_status["exceeded_count"] > 0:
                alert_msgs = " ".join(a["message"] for a in b_status["alerts"][:3])
                answer = (
                    f"No estás cumpliendo completamente tu presupuesto en {b_status['period']}: "
                    f"tienes {b_status['exceeded_count']} categoría(s) excedida(s) y {b_status['warning_count']} en alerta. "
                    f"{alert_msgs}"
                )
            elif b_status["warning_count"] > 0:
                answer = (
                    f"Vas dentro del límite en {b_status['period']}, pero con {b_status['warning_count']} "
                    f"categoría(s) cerca del umbral. Total gastado: {b_status['total_expenses_formatted']}."
                )
            else:
                answer = (
                    f"¡Sí! Estás cumpliendo todos tus presupuestos de {b_status['period']} sin alertas de exceso. "
                    f"Total gastado: {b_status['total_expenses_formatted']}."
                )
            return {
                "intent": "budget_compliance",
                "answer": answer,
                "data_sources": ["budgets", "transactions"],
                "metrics": {
                    "period": b_status["period"],
                    "exceeded_count": b_status["exceeded_count"],
                    "warning_count": b_status["warning_count"],
                    "total_expenses": b_status["total_expenses_formatted"],
                },
                "suggested_questions": SUGGESTED_QUESTIONS,
            }

        # 2. ¿Cuál es mi categoría de mayor gasto?
        if any(k in norm for k in ("categoria", "mayor gasto", "donde gasto", "en que gasto", "consumo")):
            summary = self.cashflow_svc.period_summary(user, year=ref.year, month=ref.month)
            top = summary["top_expense_categories"]
            if not top:
                answer = f"No registras gastos todavía en {summary['period']}."
                metrics: dict[str, Any] = {"period": summary["period"], "top_category": None}
            else:
                first = top[0]
                second_part = (
                    f" Le sigue '{top[1]['category']}' con {top[1]['formatted']} ({top[1]['share_pct']}%)."
                    if len(top) > 1
                    else ""
                )
                answer = (
                    f"En {summary['period']}, tu categoría de mayor gasto es '{first['category']}' "
                    f"con {first['formatted']}, lo que representa el {first['share_pct']}% de tus gastos totales "
                    f"({summary['expenses_formatted']}).{second_part}"
                )
                metrics = {"period": summary["period"], "top_categories": top[:3]}
            return {
                "intent": "top_expense_category",
                "answer": answer,
                "data_sources": ["transactions", "categories"],
                "metrics": metrics,
                "suggested_questions": SUGGESTED_QUESTIONS,
            }

        # 3. ¿Cuánto puedo ahorrar?
        if any(k in norm for k in ("ahorr", "excedente", "guardar")):
            summary = self.cashflow_svc.period_summary(user, year=ref.year, month=ref.month)
            obligations = self.obligations_svc.get_payment_calendar(user, horizon_days=30)
            sav = to_decimal(summary["savings"])
            due_30 = to_decimal(obligations["upcoming_due_amount"])
            safe_savings = max(ZERO, to_decimal(sav - due_30))
            if sav > ZERO:
                answer = (
                    f"En {summary['period']} tienes un ahorro neto de {summary['savings_formatted']} "
                    f"(tasa de ahorro del {summary['savings_rate_pct']}% sobre ingresos de {summary['income_formatted']}). "
                    f"Considerando obligaciones próximas por {obligations['upcoming_due_formatted']}, "
                    f"tu capacidad de ahorro disponible inmediata es de {format_currency(safe_savings, user.currency)}."
                )
            else:
                answer = (
                    f"En {summary['period']} tus gastos ({summary['expenses_formatted']}) superan tus ingresos "
                    f"({summary['income_formatted']}), generando un déficit de {summary['savings_formatted']}. "
                    "Conviene recortar las categorías de mayor consumo antes de fijar una cuota de ahorro."
                )
            return {
                "intent": "savings_capacity",
                "answer": answer,
                "data_sources": ["cashflow", "obligations"],
                "metrics": {
                    "period": summary["period"],
                    "net_savings": summary["savings_formatted"],
                    "savings_rate_pct": summary["savings_rate_pct"],
                    "upcoming_obligations_30d": obligations["upcoming_due_formatted"],
                    "safe_savings_capacity": format_currency(safe_savings, user.currency),
                },
                "suggested_questions": SUGGESTED_QUESTIONS,
            }

        # 4. Proyección futura (evaluar antes de "flujo de caja" para capturar "proyecta mi flujo de caja")
        if any(k in norm for k in ("proyec", "futuro", "proximo mes", "pronostico")):
            proj = self.intel_svc.project_finances(user, horizon_months=3, history_months=6, reference_date=ref)
            first_p = proj["projections"][0]
            answer = (
                f"Según el modelo {proj['model']} (periodo analizado: {proj['analyzed_period']['from']} a "
                f"{proj['analyzed_period']['to']}), para {first_p['period']} se proyectan ingresos de "
                f"{first_p['projected_income_formatted']}, gastos de {first_p['projected_expenses_formatted']} "
                f"y un flujo neto de {first_p['projected_net_formatted']} "
                f"(incertidumbre relativa del {proj['uncertainty']['relative_uncertainty_pct']}% al 80% de confianza)."
            )
            return {
                "intent": "financial_projection",
                "answer": answer,
                "data_sources": ["analytics", "cashflow"],
                "metrics": {"next_month": first_p, "uncertainty": proj["uncertainty"]},
                "suggested_questions": SUGGESTED_QUESTIONS,
            }

        # 5. ¿Cómo cambió mi flujo de caja?
        if any(k in norm for k in ("flujo de caja", "cambio", "compar", "mes pasado", "evolucion")):
            comp = self.cashflow_svc.compare_periods(
                user, year_a=ref.year, month_a=ref.month, year_b=prev_y, month_b=prev_m
            )
            cur = comp["current_period"]
            prev = comp["previous_period"]
            deltas = comp["deltas"]
            sav_diff = to_decimal(deltas["savings_diff"])
            direction = "mejoró" if sav_diff > ZERO else ("disminuyó" if sav_diff < ZERO else "se mantuvo igual")
            answer = (
                f"Tu flujo de caja neto {direction} entre {prev['period']} ({prev['savings_formatted']}) y "
                f"{cur['period']} ({cur['savings_formatted']}), con una variación de "
                f"{format_currency(sav_diff, user.currency)}. "
                f"Los ingresos pasaron de {prev['income_formatted']} a {cur['income_formatted']} "
                f"({deltas['income_pct']}%), y los gastos de {prev['expenses_formatted']} a "
                f"{cur['expenses_formatted']} ({deltas['expenses_pct']}%)."
            )
            return {
                "intent": "cashflow_change",
                "answer": answer,
                "data_sources": ["cashflow", "transactions"],
                "metrics": comp,
                "suggested_questions": SUGGESTED_QUESTIONS,
            }

        # 6. Deudas / Obligaciones / Vencimientos
        if any(k in norm for k in ("deuda", "cuota", "vencimiento", "obligacion", "pagar")):
            cal = self.obligations_svc.get_payment_calendar(user, horizon_days=60)
            if not cal["calendar"]:
                answer = f"No tienes cuotas con vencimiento en los próximos 60 días. Deuda total pendiente: {cal['total_remaining_formatted']}."
            else:
                nxt = cal["calendar"][0]
                answer = (
                    f"Tienes una deuda pendiente total de {cal['total_remaining_formatted']} y pagos próximos por "
                    f"{cal['upcoming_due_formatted']} en los siguientes 60 días. El vencimiento más cercano es "
                    f"'{nxt['title']}' ({nxt['creditor']}) el {nxt['due_date']} por {nxt['amount_formatted']}."
                )
            return {
                "intent": "obligations_status",
                "answer": answer,
                "data_sources": ["obligations"],
                "metrics": {
                    "total_remaining_debt": cal["total_remaining_formatted"],
                    "upcoming_60d": cal["upcoming_due_formatted"],
                    "upcoming_count": len(cal["calendar"]),
                },
                "suggested_questions": SUGGESTED_QUESTIONS,
            }

        # 7. ¿Cuánto gasté este mes? (o resumen general)
        summary = self.cashflow_svc.period_summary(user, year=ref.year, month=ref.month)
        balances = self.accounts_svc.total_balance_by_currency(user.id)
        bal_str = balances.get(user.currency, {}).get("formatted", format_currency(ZERO, user.currency))

        if any(k in norm for k in ("cuanto gaste", "gaste", "gastos", "egresos")):
            answer = (
                f"En {summary['period']} has gastado {summary['expenses_formatted']} en {summary['transaction_count']} "
                f"movimientos registrados. Tus ingresos del mismo periodo son {summary['income_formatted']}, "
                f"dejando un saldo neto del mes de {summary['savings_formatted']}."
            )
            intent = "monthly_spending"
        else:
            answer = (
                f"Resumen financiero real de {summary['period']}: saldo consolidado en cuentas de {bal_str}, "
                f"ingresos del mes de {summary['income_formatted']}, gastos de {summary['expenses_formatted']} "
                f"y ahorro neto de {summary['savings_formatted']} ({summary['savings_rate_pct']}%)."
            )
            intent = "general_summary"

        return {
            "intent": intent,
            "answer": answer,
            "data_sources": ["accounts", "transactions", "cashflow"],
            "metrics": {
                "period": summary["period"],
                "total_balance": bal_str,
                "income": summary["income_formatted"],
                "expenses": summary["expenses_formatted"],
                "savings": summary["savings_formatted"],
            },
            "suggested_questions": SUGGESTED_QUESTIONS,
        }
