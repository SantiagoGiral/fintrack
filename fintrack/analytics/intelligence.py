"""Motor de Inteligencia Financiera: proyecciones con incertidumbre, gastos atípicos y recomendaciones."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any

import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest
from sklearn.linear_model import Ridge
from sqlalchemy.orm import Session

from fintrack.budgets.service import BudgetsService
from fintrack.cashflow.obligations import ObligationsService
from fintrack.cashflow.service import CashflowService, _shift_month
from fintrack.decimal_utils import ZERO, decimal_str, format_currency, to_decimal
from fintrack.models import Transaction, User


class FinancialIntelligenceService:
    """Analiza datos históricos reales del usuario para proyectar, detectar anomalías y recomendar."""

    def __init__(self, db: Session) -> None:
        self.db = db
        self.cashflow_svc = CashflowService(db)
        self.budgets_svc = BudgetsService(db)
        self.obligations_svc = ObligationsService(db)

    def project_finances(
        self,
        user: User,
        *,
        horizon_months: int = 3,
        history_months: int = 6,
        reference_date: date | None = None,
    ) -> dict[str, Any]:
        """Proyecta ingresos, gastos y flujo de caja futuro con supuestos e intervalos de incertidumbre."""
        ref = reference_date or date.today()
        cf = self.cashflow_svc.monthly_cashflow(user, months=history_months, reference_date=ref)
        series = cf["series"]

        # Filtrar meses con actividad o usar toda la ventana si hay al menos un dato
        incomes = np.array([float(to_decimal(p["inflows"])) for p in series], dtype=float)
        expenses = np.array([float(to_decimal(p["outflows"])) for p in series], dtype=float)
        non_zero_months = int(np.sum((incomes > 0) | (expenses > 0)))

        x = np.arange(len(series), dtype=float).reshape(-1, 1)
        x_future = np.arange(len(series), len(series) + horizon_months, dtype=float).reshape(-1, 1)

        if non_zero_months >= 3:
            model_name = "Regresión Lineal Regularizada (Ridge, Scikit-learn)"
            inc_model = Ridge(alpha=1.0).fit(x, incomes)
            exp_model = Ridge(alpha=1.0).fit(x, expenses)
            pred_inc = np.maximum(0.0, inc_model.predict(x_future))
            pred_exp = np.maximum(0.0, exp_model.predict(x_future))

            inc_residuals = incomes - inc_model.predict(x)
            exp_residuals = expenses - exp_model.predict(x)
            inc_std = float(np.std(inc_residuals, ddof=1)) if len(series) > 2 else float(np.std(incomes))
            exp_std = float(np.std(exp_residuals, ddof=1)) if len(series) > 2 else float(np.std(expenses))
        else:
            model_name = "Promedio Histórico Conservador (muestra histórica reducida)"
            active_inc = incomes[incomes > 0]
            active_exp = expenses[expenses > 0]
            mean_inc = float(np.mean(active_inc)) if len(active_inc) else 0.0
            mean_exp = float(np.mean(active_exp)) if len(active_exp) else 0.0
            pred_inc = np.full(horizon_months, mean_inc, dtype=float)
            pred_exp = np.full(horizon_months, mean_exp, dtype=float)
            inc_std = mean_inc * 0.20
            exp_std = mean_exp * 0.20

        # Margen de incertidumbre (banda ~80%: z = 1.28 * error estándar, creciendo con el horizonte)
        z_factor = 1.28
        running_balance = to_decimal(cf["closing_balance"])
        projections: list[dict[str, Any]] = []

        for step in range(horizon_months):
            y, m = _shift_month(ref.year, ref.month, step + 1)
            ym = f"{y:04d}-{m:02d}"
            horizon_scale = float(np.sqrt(step + 1))

            inc_est = to_decimal(pred_inc[step])
            exp_est = to_decimal(pred_exp[step])
            net_est = to_decimal(inc_est - exp_est)
            running_balance = to_decimal(running_balance + net_est)

            inc_margin = to_decimal(z_factor * inc_std * horizon_scale)
            exp_margin = to_decimal(z_factor * exp_std * horizon_scale)
            net_margin = to_decimal(z_factor * float(np.sqrt(inc_std**2 + exp_std**2)) * horizon_scale)

            projections.append(
                {
                    "period": ym,
                    "projected_income": decimal_str(inc_est),
                    "projected_income_formatted": format_currency(inc_est, user.currency),
                    "income_lower_bound": decimal_str(max(ZERO, inc_est - inc_margin)),
                    "income_upper_bound": decimal_str(inc_est + inc_margin),
                    "projected_expenses": decimal_str(exp_est),
                    "projected_expenses_formatted": format_currency(exp_est, user.currency),
                    "expenses_lower_bound": decimal_str(max(ZERO, exp_est - exp_margin)),
                    "expenses_upper_bound": decimal_str(exp_est + exp_margin),
                    "projected_net_cashflow": decimal_str(net_est),
                    "projected_net_formatted": format_currency(net_est, user.currency),
                    "net_lower_bound": decimal_str(net_est - net_margin),
                    "net_upper_bound": decimal_str(net_est + net_margin),
                    "projected_cumulative_balance": decimal_str(running_balance),
                    "projected_cumulative_formatted": format_currency(running_balance, user.currency),
                }
            )

        mean_total_flow = float(np.mean(incomes + expenses)) if len(series) else 0.0
        combined_std = float(np.sqrt(inc_std**2 + exp_std**2))
        rel_uncertainty = round(min(95.0, (combined_std / max(1.0, mean_total_flow)) * 100.0), 2) if mean_total_flow > 0 else 50.0

        return {
            "currency": user.currency,
            "analyzed_period": {
                "from": series[0]["period"] if series else None,
                "to": series[-1]["period"] if series else None,
                "months_analyzed": len(series),
                "active_months": non_zero_months,
            },
            "model": model_name,
            "assumptions": [
                f"Basado en {len(series)} meses de historial real ({series[0]['period']} a {series[-1]['period']}).",
                "Excluye transferencias internas y transacciones anuladas para evitar distorsión de ingresos/gastos.",
                "Asume continuidad de la tendencia histórica sin choques extraordinarios no registrados.",
                "La amplitud del intervalo de incertidumbre crece proporcionalmente con sqrt(horizonte).",
            ],
            "uncertainty": {
                "confidence_level_pct": 80,
                "income_std_error": decimal_str(to_decimal(inc_std)),
                "expense_std_error": decimal_str(to_decimal(exp_std)),
                "relative_uncertainty_pct": rel_uncertainty,
                "note": (
                    "Menor incertidumbre implica mayor estabilidad histórica; con pocos meses de historial "
                    "la proyección debe interpretarse como estimación orientativa."
                ),
            },
            "historical_series": series,
            "projections": projections,
        }

    def detect_atypical_expenses(self, user: User, *, months: int = 6) -> list[dict[str, Any]]:
        """Identifica gastos atípicos combinando Isolation Forest y desviación por categoría."""
        txs = (
            self.db.query(Transaction)
            .filter(
                Transaction.user_id == user.id,
                Transaction.tx_type == "expense",
                Transaction.is_voided.is_(False),
            )
            .order_by(Transaction.tx_date.desc())
            .limit(1000)
            .all()
        )
        if len(txs) < 6:
            return []

        df = pd.DataFrame(
            [
                {
                    "id": t.id,
                    "tx_date": t.tx_date.isoformat(),
                    "amount": float(to_decimal(t.amount)),
                    "amount_dec": to_decimal(t.amount),
                    "description": t.description,
                    "category": t.category.name if t.category else "Sin categoría",
                }
                for t in txs
            ]
        )

        # Estadísticas por categoría
        cat_stats = df.groupby("category")["amount"].agg(["mean", "std", "count"]).reset_index()
        df = df.merge(cat_stats, on="category", how="left")
        df["ratio_to_cat_mean"] = df["amount"] / df["mean"].replace(0, 1.0)
        df["z_score"] = np.where(
            df["std"].fillna(0) > 1e-6,
            (df["amount"] - df["mean"]) / df["std"],
            0.0,
        )

        # Isolation Forest sobre monto + ratio respecto a categoría
        feats = df[["amount", "ratio_to_cat_mean"]].to_numpy(dtype=float)
        iso = IsolationForest(n_estimators=100, contamination=0.10, random_state=42)
        preds = iso.fit_predict(feats)
        df["is_iso_outlier"] = preds == -1

        # Filtrar gastos realmente elevados (evita marcar compras muy pequeñas como gasto atípico preocupante)
        global_median = float(df["amount"].median())
        flagged = df[
            (df["amount"] > global_median * 1.35)
            & ((df["is_iso_outlier"]) | (df["z_score"] >= 2.0) | ((df["count"] >= 2) & (df["ratio_to_cat_mean"] >= 2.1)))
        ].sort_values(by="amount", ascending=False)

        results: list[dict[str, Any]] = []
        for _, row in flagged.head(10).iterrows():
            ratio = round(float(row["ratio_to_cat_mean"]), 2)
            cat_avg = to_decimal(row["mean"])
            results.append(
                {
                    "transaction_id": int(row["id"]),
                    "tx_date": str(row["tx_date"]),
                    "category": str(row["category"]),
                    "description": str(row["description"]),
                    "amount": decimal_str(row["amount_dec"]),
                    "amount_formatted": format_currency(row["amount_dec"], user.currency),
                    "category_average_formatted": format_currency(cat_avg, user.currency),
                    "ratio_to_category_mean": ratio,
                    "reason": (
                        f"Gasto de {format_currency(row['amount_dec'], user.currency)} en '{row['category']}' "
                        f"equivale a {ratio}x el promedio histórico de la categoría "
                        f"({format_currency(cat_avg, user.currency)})."
                    ),
                }
            )
        return results

    def category_growth_analysis(
        self,
        user: User,
        *,
        reference_date: date | None = None,
    ) -> list[dict[str, Any]]:
        """Identifica categorías de gasto con mayor crecimiento entre el mes actual y el anterior."""
        ref = reference_date or date.today()
        prev_y, prev_m = _shift_month(ref.year, ref.month, -1)

        cur_summary = self.cashflow_svc.period_summary(user, year=ref.year, month=ref.month)
        prev_summary = self.cashflow_svc.period_summary(user, year=prev_y, month=prev_m)

        cur_map = {c["category"]: to_decimal(c["amount"]) for c in cur_summary["top_expense_categories"]}
        prev_map = {c["category"]: to_decimal(c["amount"]) for c in prev_summary["top_expense_categories"]}

        all_cats = sorted(set(cur_map) | set(prev_map))
        growth_rows: list[dict[str, Any]] = []
        for cat in all_cats:
            cur_val = cur_map.get(cat, ZERO)
            prev_val = prev_map.get(cat, ZERO)
            diff = to_decimal(cur_val - prev_val)
            if prev_val > ZERO:
                pct = round(float((diff / prev_val) * Decimal("100")), 2)
            elif cur_val > ZERO:
                pct = 100.0
            else:
                pct = 0.0

            growth_rows.append(
                {
                    "category": cat,
                    "current_amount": decimal_str(cur_val),
                    "current_formatted": format_currency(cur_val, user.currency),
                    "previous_amount": decimal_str(prev_val),
                    "previous_formatted": format_currency(prev_val, user.currency),
                    "delta_amount": decimal_str(diff),
                    "delta_formatted": format_currency(diff, user.currency),
                    "growth_pct": pct,
                }
            )

        growth_rows.sort(key=lambda r: (r["growth_pct"], float(to_decimal(r["delta_amount"]))), reverse=True)
        return growth_rows

    def full_intelligence_report(
        self,
        user: User,
        *,
        horizon_months: int = 3,
        history_months: int = 6,
        reference_date: date | None = None,
    ) -> dict[str, Any]:
        """Genera el reporte integral de inteligencia financiera con recomendaciones basadas en datos."""
        ref = reference_date or date.today()
        projection = self.project_finances(
            user,
            horizon_months=horizon_months,
            history_months=history_months,
            reference_date=ref,
        )
        atypical = self.detect_atypical_expenses(user, months=history_months)
        growth = self.category_growth_analysis(user, reference_date=ref)
        budgets = self.budgets_svc.get_budget_status(user, year=ref.year, month=ref.month)
        obligations = self.obligations_svc.get_payment_calendar(user)

        # Tendencia de ahorro histórica
        hist = projection["historical_series"]
        rates = [p["savings_rate_pct"] for p in hist if to_decimal(p["inflows"]) > ZERO]
        avg_savings_rate = round(float(np.mean(rates)), 2) if rates else 0.0
        if len(rates) >= 2:
            slope = float(np.polyfit(np.arange(len(rates)), rates, 1)[0])
            trend_label = "creciente" if slope > 0.5 else ("decreciente" if slope < -0.5 else "estable")
        else:
            slope = 0.0
            trend_label = "insuficiente"

        # Recomendaciones accionables basadas únicamente en hechos calculados
        recommendations: list[dict[str, str]] = []

        if budgets["exceeded_count"] > 0:
            top_alert = budgets["alerts"][0]
            recommendations.append(
                {
                    "priority": "high",
                    "area": "Presupuestos",
                    "recommendation": f"Existen {budgets['exceeded_count']} presupuesto(s) excedido(s). {top_alert['message']}",
                }
            )

        if growth and growth[0]["growth_pct"] >= 15.0 and to_decimal(growth[0]["delta_amount"]) > ZERO:
            g0 = growth[0]
            recommendations.append(
                {
                    "priority": "medium",
                    "area": "Control de Gastos",
                    "recommendation": (
                        f"La categoría '{g0['category']}' creció {g0['growth_pct']}% frente al mes anterior "
                        f"(+{g0['delta_formatted']}). Revisa si corresponde a gasto extraordinario o ajuste estructural."
                    ),
                }
            )

        if atypical:
            recommendations.append(
                {
                    "priority": "medium",
                    "area": "Gastos Atípicos",
                    "recommendation": (
                        f"Se detectaron {len(atypical)} gasto(s) estadísticamente atípico(s). "
                        f"El mayor fue: {atypical[0]['reason']}"
                    ),
                }
            )

        if avg_savings_rate < 15.0:
            recommendations.append(
                {
                    "priority": "high",
                    "area": "Ahorro",
                    "recommendation": (
                        f"Tu tasa promedio de ahorro histórico es {avg_savings_rate}% (tendencia {trend_label}). "
                        "Definir una meta automática del 15%-20% sobre ingresos mejorará tu liquidez."
                    ),
                }
            )
        else:
            recommendations.append(
                {
                    "priority": "low",
                    "area": "Ahorro e Inversión",
                    "recommendation": (
                        f"Mantienes una tasa promedio de ahorro saludable de {avg_savings_rate}% (tendencia {trend_label}). "
                        "Considera destinar parte del excedente a fondo de reserva o amortización anticipada de deuda."
                    ),
                }
            )

        if to_decimal(obligations["upcoming_due_amount"]) > ZERO:
            recommendations.append(
                {
                    "priority": "medium",
                    "area": "Obligaciones",
                    "recommendation": (
                        f"Tienes obligaciones próximas por {obligations['upcoming_due_formatted']} en los próximos 60 días. "
                        "Reserva liquidez en tu cuenta principal antes de las fechas de vencimiento."
                    ),
                }
            )

        return {
            "currency": user.currency,
            "savings_trend": {
                "average_savings_rate_pct": avg_savings_rate,
                "slope_per_month": round(slope, 2),
                "direction": trend_label,
            },
            "projection": projection,
            "atypical_expenses": atypical,
            "category_growth": growth[:8],
            "recommendations": recommendations,
        }
