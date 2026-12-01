"""Pruebas de Inteligencia Financiera: proyecciones con incertidumbre, gastos atípicos y crecimiento."""

from __future__ import annotations

from sqlalchemy.orm import Session

from fintrack.analytics.intelligence import FinancialIntelligenceService
from fintrack.decimal_utils import to_decimal
from fintrack.models import User


def test_projections_include_assumptions_period_and_uncertainty_bounds(db_session: Session) -> None:
    demo = db_session.query(User).filter(User.username == "demo").first()
    assert demo is not None

    report = FinancialIntelligenceService(db_session).full_intelligence_report(
        demo, horizon_months=3, history_months=6
    )

    proj = report["projection"]
    assert proj["analyzed_period"]["months_analyzed"] == 6
    assert len(proj["assumptions"]) >= 3
    assert proj["uncertainty"]["confidence_level_pct"] == 80
    assert proj["uncertainty"]["relative_uncertainty_pct"] >= 0
    assert len(proj["projections"]) == 3

    for step in proj["projections"]:
        low = to_decimal(step["net_lower_bound"])
        est = to_decimal(step["projected_net_cashflow"])
        high = to_decimal(step["net_upper_bound"])
        assert low <= est <= high

    # Debe detectar la campaña atípica de Marketing Digital (3,650,000 COP) en el historial demo
    atypical = report["atypical_expenses"]
    assert len(atypical) >= 1
    assert any(a["category"] == "Marketing Digital" for a in atypical)

    # Debe identificar categorías con mayor crecimiento y generar recomendaciones concretas
    assert len(report["category_growth"]) >= 1
    assert report["category_growth"][0]["category"] == "Marketing Digital"
    assert len(report["recommendations"]) >= 2
