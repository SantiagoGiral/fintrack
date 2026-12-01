"""Pruebas de exportación a Excel (.xlsx), PDF (.pdf) con Matplotlib y flujo E2E de la API."""

from __future__ import annotations

import io

from fastapi.testclient import TestClient
from openpyxl import load_workbook

from tests.conftest import auth_headers


def test_export_excel_and_pdf_reports(client: TestClient) -> None:
    demo_h = auth_headers(client, "demo", "FintrackDemo!2026")

    # 1. Exportación a Excel (.xlsx)
    xlsx_res = client.get("/api/v1/reports/export/excel", headers=demo_h)
    assert xlsx_res.status_code == 200
    assert "spreadsheetml" in xlsx_res.headers["content-type"]

    wb = load_workbook(io.BytesIO(xlsx_res.content))
    assert set(wb.sheetnames) == {"Resumen Ejecutivo", "Transacciones", "Presupuestos", "Flujo de Caja"}
    assert wb["Transacciones"].max_row >= 5

    # 2. Exportación a PDF (.pdf) con gráfico Matplotlib incrustado
    pdf_res = client.get("/api/v1/reports/export/pdf", headers=demo_h)
    assert pdf_res.status_code == 200
    assert pdf_res.headers["content-type"] == "application/pdf"
    assert pdf_res.content.startswith(b"%PDF-")
    assert len(pdf_res.content) > 5_000  # Contiene tablas + gráfico PNG Matplotlib


def test_registration_profile_currency_and_frontend_served(client: TestClient) -> None:
    # Frontend HTML servido en /
    home = client.get("/")
    assert home.status_code == 200
    assert "FINTRACK" in home.text

    # Registro de nuevo usuario en USD
    reg = client.post(
        "/api/v1/auth/register",
        json={
            "username": "nuevo_emprendedor",
            "email": "nuevo@fintrack.test",
            "full_name": "Mateo Rojas",
            "password": "MiPasswordSeguro!2026",
            "profile_type": "entrepreneur",
            "business_name": "Café Digital",
            "currency": "USD",
            "locale": "en-US",
        },
    )
    assert reg.status_code == 201
    token = reg.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}

    # Cambiar moneda del perfil a EUR
    upd = client.patch("/api/v1/auth/profile", headers=headers, json={"currency": "EUR"})
    assert upd.status_code == 200
    assert upd.json()["currency"] == "EUR"
    assert upd.json()["locale"] == "es-ES"

    # Logout revoca la sesión
    assert client.post("/api/v1/auth/logout", headers=headers).status_code == 200
    assert client.get("/api/v1/auth/me", headers=headers).status_code == 401
