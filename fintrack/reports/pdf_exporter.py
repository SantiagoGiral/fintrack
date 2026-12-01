"""Exportador de informes mensuales a PDF con ReportLab y gráficos Matplotlib incrustados."""

from __future__ import annotations

import io
from datetime import date

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.platypus import Image, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from sqlalchemy.orm import Session

from fintrack.analytics.intelligence import FinancialIntelligenceService
from fintrack.budgets.service import BudgetsService
from fintrack.cashflow.service import CashflowService
from fintrack.decimal_utils import to_decimal
from fintrack.models import User


def _render_cashflow_chart_png(series: list[dict], currency: str) -> io.BytesIO:
    periods = [p["period"] for p in series]
    inflows = [float(to_decimal(p["inflows"])) for p in series]
    outflows = [float(to_decimal(p["outflows"])) for p in series]
    nets = [float(to_decimal(p["net_cashflow"])) for p in series]

    fig, ax = plt.subplots(figsize=(6.4, 2.7), dpi=140)
    x = range(len(periods))
    w = 0.35
    ax.bar([i - w / 2 for i in x], inflows, width=w, label="Ingresos", color="#10b981")
    ax.bar([i + w / 2 for i in x], outflows, width=w, label="Gastos", color="#ef4444")
    ax.plot(list(x), nets, color="#0284c7", marker="o", linewidth=2, label="Flujo Neto")
    ax.set_xticks(list(x))
    ax.set_xticklabels(periods, fontsize=8)
    ax.set_title(f"Evolución Mensual de Flujo de Caja ({currency})", fontsize=10, fontweight="bold")
    ax.grid(axis="y", linestyle="--", alpha=0.35)
    ax.legend(fontsize=8)
    fig.tight_layout()

    img_buf = io.BytesIO()
    fig.savefig(img_buf, format="png")
    plt.close(fig)
    img_buf.seek(0)
    return img_buf


def generate_pdf_report(db: Session, user: User, *, year: int, month: int) -> bytes:
    """Genera un informe ejecutivo financiero en PDF listo para descarga."""
    cf_svc = CashflowService(db)
    bud_svc = BudgetsService(db)
    intel_svc = FinancialIntelligenceService(db)

    ref = date(year, month, 1)
    summary = cf_svc.period_summary(user, year=year, month=month)
    cashflow = cf_svc.monthly_cashflow(user, months=6, reference_date=ref)
    budgets = bud_svc.get_budget_status(user, year=year, month=month)
    intel = intel_svc.full_intelligence_report(user, horizon_months=3, history_months=6, reference_date=ref)

    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=letter,
        leftMargin=0.65 * inch,
        rightMargin=0.65 * inch,
        topMargin=0.65 * inch,
        bottomMargin=0.65 * inch,
    )
    styles = getSampleStyleSheet()
    elements = []

    elements.append(Paragraph(f"<b>FINTRACK — Informe Financiero ({year:04d}-{month:02d})</b>", styles["Title"]))
    owner_line = f"Titular: {user.full_name}"
    if user.business_name:
        owner_line += f" · Organización: {user.business_name}"
    owner_line += f" · Moneda: {user.currency}"
    elements.append(Paragraph(owner_line, styles["Normal"]))
    elements.append(Spacer(1, 12))

    # Tabla KPIs
    kpi_data = [
        ["Ingresos del Mes", "Gastos del Mes", "Ahorro Neto", "Tasa de Ahorro"],
        [
            summary["income_formatted"],
            summary["expenses_formatted"],
            summary["savings_formatted"],
            f"{summary['savings_rate_pct']}%",
        ],
    ]
    kpi_table = Table(kpi_data, colWidths=[1.75 * inch] * 4)
    kpi_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#0f172a")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("ALIGN", (0, 0), (-1, -1), "CENTER"),
                ("BACKGROUND", (0, 1), (-1, 1), colors.HexColor("#f1f5f9")),
                ("GRID", (0, 0), (-1, -1), 0.5, colors.HexColor("#cbd5e1")),
                ("TOPPADDING", (0, 0), (-1, -1), 7),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
            ]
        )
    )
    elements.append(kpi_table)
    elements.append(Spacer(1, 14))

    # Gráfico Matplotlib incrustado
    if cashflow["series"]:
        chart_png = _render_cashflow_chart_png(cashflow["series"], user.currency)
        elements.append(Image(chart_png, width=6.6 * inch, height=2.8 * inch))
        elements.append(Spacer(1, 12))

    # Categorías de mayor consumo
    elements.append(Paragraph("<b>Principales Categorías de Gasto</b>", styles["Heading3"]))
    cat_rows = [["Categoría", "Monto", "Participación"]]
    for c in summary["top_expense_categories"][:8]:
        cat_rows.append([c["category"], c["formatted"], f"{c['share_pct']}%"])
    if len(cat_rows) == 1:
        cat_rows.append(["Sin gastos registrados en el periodo", "-", "0%"])

    cat_table = Table(cat_rows, colWidths=[3.4 * inch, 1.9 * inch, 1.3 * inch])
    cat_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1e293b")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#cbd5e1")),
                ("ALIGN", (1, 1), (-1, -1), "RIGHT"),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )
    elements.append(cat_table)
    elements.append(Spacer(1, 12))

    # Presupuestos
    if budgets["budgets"]:
        elements.append(Paragraph("<b>Seguimiento de Presupuestos</b>", styles["Heading3"]))
        bud_rows = [["Categoría", "Límite", "Ejecutado", "%", "Estado"]]
        for b in budgets["budgets"][:8]:
            bud_rows.append(
                [b["category_name"], b["limit_formatted"], b["spent_formatted"], f"{b['execution_pct']}%", b["status"].upper()]
            )
        bud_table = Table(bud_rows, colWidths=[2.3 * inch, 1.3 * inch, 1.3 * inch, 0.7 * inch, 1.0 * inch])
        bud_table.setStyle(
            TableStyle(
                [
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1e293b")),
                    ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                    ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#cbd5e1")),
                    ("TOPPADDING", (0, 0), (-1, -1), 5),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
                ]
            )
        )
        elements.append(bud_table)
        elements.append(Spacer(1, 12))

    # Recomendaciones basadas en datos
    elements.append(Paragraph("<b>Hallazgos y Recomendaciones de Inteligencia Financiera</b>", styles["Heading3"]))
    for rec in intel["recommendations"][:5]:
        elements.append(Paragraph(f"• <b>[{rec['area']}]</b> {rec['recommendation']}", styles["Normal"]))
        elements.append(Spacer(1, 4))

    doc.build(elements)
    return buf.getvalue()
