"""Endpoints de generación y exportación de informes financieros (Excel, PDF y comparativos)."""

from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends, Response
from sqlalchemy.orm import Session

from fintrack.api.dependencies import require_permission
from fintrack.cashflow.service import CashflowService, _shift_month
from fintrack.database import get_db
from fintrack.models import User
from fintrack.reports.excel_exporter import generate_excel_report
from fintrack.reports.pdf_exporter import generate_pdf_report

router = APIRouter(prefix="/reports", tags=["Reportes y Exportación"])


@router.get("/monthly")
def get_monthly_report_json(
    year: int | None = None,
    month: int | None = None,
    user: User = Depends(require_permission("reports:export")),
    db: Session = Depends(get_db),
) -> dict:
    today = date.today()
    y = year or today.year
    m = month or today.month
    py, pm = _shift_month(y, m, -1)
    return CashflowService(db).compare_periods(user, year_a=y, month_a=m, year_b=py, month_b=pm)


@router.get("/export/excel")
def export_excel(
    year: int | None = None,
    month: int | None = None,
    user: User = Depends(require_permission("reports:export")),
    db: Session = Depends(get_db),
) -> Response:
    today = date.today()
    y = year or today.year
    m = month or today.month
    content = generate_excel_report(db, user, year=y, month=m)
    filename = f"fintrack_informe_{y:04d}_{m:02d}.xlsx"
    return Response(
        content=content,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/export/pdf")
def export_pdf(
    year: int | None = None,
    month: int | None = None,
    user: User = Depends(require_permission("reports:export")),
    db: Session = Depends(get_db),
) -> Response:
    today = date.today()
    y = year or today.year
    m = month or today.month
    content = generate_pdf_report(db, user, year=y, month=m)
    filename = f"fintrack_informe_{y:04d}_{m:02d}.pdf"
    return Response(
        content=content,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
