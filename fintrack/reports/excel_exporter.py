"""Exportador de informes financieros multi-hoja a Excel (.xlsx) con openpyxl."""

from __future__ import annotations

import calendar
import io
from datetime import date

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from sqlalchemy.orm import Session

from fintrack.accounts.service import AccountsService
from fintrack.budgets.service import BudgetsService
from fintrack.cashflow.service import CashflowService
from fintrack.decimal_utils import to_decimal
from fintrack.models import User
from fintrack.transactions.service import TransactionsService


def generate_excel_report(db: Session, user: User, *, year: int, month: int) -> bytes:
    """Construye un libro Excel profesional con Resumen, Transacciones, Presupuestos y Flujo de Caja."""
    wb = Workbook()

    header_fill = PatternFill(start_color="0F172A", end_color="0F172A", fill_type="solid")
    header_font = Font(color="FFFFFF", bold=True)
    title_font = Font(size=14, bold=True, color="0F172A")

    cf_svc = CashflowService(db)
    bud_svc = BudgetsService(db)
    acc_svc = AccountsService(db)
    tx_svc = TransactionsService(db)

    summary = cf_svc.period_summary(user, year=year, month=month)
    cashflow = cf_svc.monthly_cashflow(user, months=6, reference_date=date(year, month, 1))
    budgets = bud_svc.get_budget_status(user, year=year, month=month)
    accounts = acc_svc.list_accounts(user.id)

    last_day = calendar.monthrange(year, month)[1]
    txs = tx_svc.list_transactions(
        user.id,
        start_date=date(year, month, 1),
        end_date=date(year, month, last_day),
        limit=1000,
    )

    # 1. Hoja Resumen Ejecutivo
    ws_sum = wb.active
    ws_sum.title = "Resumen Ejecutivo"
    ws_sum["A1"] = f"FINTRACK — Informe Financiero Mensual ({year:04d}-{month:02d})"
    ws_sum["A1"].font = title_font
    ws_sum["A2"] = f"Titular: {user.full_name} | Moneda: {user.currency}"

    ws_sum.append([])
    ws_sum.append(["Indicador", "Valor Exacto", "Formato Regional"])
    for cell in ws_sum[4]:
        cell.fill = header_fill
        cell.font = header_font

    ws_sum.append(["Ingresos del Mes", float(to_decimal(summary["income"])), summary["income_formatted"]])
    ws_sum.append(["Gastos del Mes", float(to_decimal(summary["expenses"])), summary["expenses_formatted"]])
    ws_sum.append(["Ahorro Neto", float(to_decimal(summary["savings"])), summary["savings_formatted"]])
    ws_sum.append(["Tasa de Ahorro (%)", summary["savings_rate_pct"], f"{summary['savings_rate_pct']}%"])

    ws_sum.append([])
    ws_sum.append(["Cuentas Activas", "Tipo", "Moneda", "Saldo Actual"])
    hdr_row = ws_sum.max_row
    for cell in ws_sum[hdr_row]:
        cell.fill = header_fill
        cell.font = header_font
    for acc in accounts:
        ws_sum.append([acc.name, acc.account_type, acc.currency, float(to_decimal(acc.current_balance))])

    # 2. Hoja Transacciones
    ws_tx = wb.create_sheet("Transacciones")
    ws_tx.append(["ID", "Fecha", "Tipo", "Cuenta", "Categoría", "Descripción", "Etiquetas", "Monto", "Moneda"])
    for cell in ws_tx[1]:
        cell.fill = header_fill
        cell.font = header_font
    for t in txs:
        ws_tx.append(
            [
                t.id,
                t.tx_date.isoformat(),
                t.tx_type,
                t.account.name if t.account else str(t.account_id),
                t.category.name if t.category else "Sin categoría",
                t.description,
                ", ".join(t.tags or []),
                float(to_decimal(t.amount)),
                t.currency,
            ]
        )

    # 3. Hoja Presupuestos
    ws_bud = wb.create_sheet("Presupuestos")
    ws_bud.append(["Categoría", "Límite", "Gastado", "Disponible", "Ejecución (%)", "Estado"])
    for cell in ws_bud[1]:
        cell.fill = header_fill
        cell.font = header_font
    for b in budgets["budgets"]:
        ws_bud.append(
            [
                b["category_name"],
                float(to_decimal(b["limit_amount"])),
                float(to_decimal(b["spent_amount"])),
                float(to_decimal(b["remaining_amount"])),
                b["execution_pct"],
                b["status"].upper(),
            ]
        )

    # 4. Hoja Flujo de Caja
    ws_cf = wb.create_sheet("Flujo de Caja")
    ws_cf.append(["Periodo", "Entradas", "Salidas", "Flujo Neto", "Saldo Acumulado", "Tasa Ahorro (%)"])
    for cell in ws_cf[1]:
        cell.fill = header_fill
        cell.font = header_font
    for row in cashflow["series"]:
        ws_cf.append(
            [
                row["period"],
                float(to_decimal(row["inflows"])),
                float(to_decimal(row["outflows"])),
                float(to_decimal(row["net_cashflow"])),
                float(to_decimal(row["cumulative_balance"])),
                row["savings_rate_pct"],
            ]
        )

    # Autoajuste de ancho de columnas
    for ws in wb.worksheets:
        for col in ws.columns:
            max_len = max((len(str(c.value or "")) for c in col), default=10)
            ws.column_dimensions[col[0].column_letter].width = min(45, max(12, max_len + 3))
        for cell in ws[1]:
            cell.alignment = Alignment(vertical="center")

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
