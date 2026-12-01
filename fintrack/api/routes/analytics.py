"""Endpoints de Inteligencia Financiera: proyecciones con incertidumbre, gastos atípicos y recomendaciones."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from fintrack.analytics.intelligence import FinancialIntelligenceService
from fintrack.api.dependencies import require_permission
from fintrack.database import get_db
from fintrack.models import User

router = APIRouter(prefix="/analytics", tags=["Inteligencia Financiera"])


@router.get("/overview")
def get_intelligence_report(
    horizon_months: int = 3,
    history_months: int = 6,
    user: User = Depends(require_permission("analytics:read")),
    db: Session = Depends(get_db),
) -> dict:
    return FinancialIntelligenceService(db).full_intelligence_report(
        user,
        horizon_months=min(12, max(1, horizon_months)),
        history_months=min(24, max(3, history_months)),
    )


@router.get("/projections")
def get_projections(
    horizon_months: int = 3,
    history_months: int = 6,
    user: User = Depends(require_permission("analytics:read")),
    db: Session = Depends(get_db),
) -> dict:
    return FinancialIntelligenceService(db).project_finances(
        user,
        horizon_months=min(12, max(1, horizon_months)),
        history_months=min(24, max(3, history_months)),
    )


@router.get("/atypical-expenses")
def get_atypical_expenses(
    user: User = Depends(require_permission("analytics:read")),
    db: Session = Depends(get_db),
) -> list[dict]:
    return FinancialIntelligenceService(db).detect_atypical_expenses(user)
