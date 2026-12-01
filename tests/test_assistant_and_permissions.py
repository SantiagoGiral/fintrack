"""Pruebas del Asistente Financiero IA, aislamiento de datos por usuario y permisos RBAC."""

from __future__ import annotations

from fastapi.testclient import TestClient

from tests.conftest import auth_headers


def test_assistant_answers_real_user_questions(client: TestClient) -> None:
    demo_h = auth_headers(client, "demo", "FintrackDemo!2026")

    questions_and_intents = [
        ("¿Cuánto gasté este mes?", "monthly_spending"),
        ("¿Cuál es mi categoría de mayor gasto?", "top_expense_category"),
        ("¿Cuánto puedo ahorrar?", "savings_capacity"),
        ("¿Cómo cambió mi flujo de caja?", "cashflow_change"),
        ("¿Estoy cumpliendo mi presupuesto?", "budget_compliance"),
        ("¿Qué vencimientos o deudas tengo próximos?", "obligations_status"),
        ("¿Cómo se proyecta mi flujo de caja?", "financial_projection"),
    ]

    for question, expected_intent in questions_and_intents:
        res = client.post("/api/v1/assistant/ask", headers=demo_h, json={"question": question})
        assert res.status_code == 200
        body = res.json()
        assert body["intent"] == expected_intent
        assert "$" in body["answer"]  # Respuesta formateada con moneda real COP del usuario
        assert len(body["data_sources"]) >= 1


def test_user_data_isolation_and_rbac_permissions(client: TestClient) -> None:
    demo_h = auth_headers(client, "demo", "FintrackDemo!2026")
    personal_h = auth_headers(client, "personal", "FintrackUser!2026")
    analyst_h = auth_headers(client, "analyst", "FintrackAnalyst!2026")

    demo_accounts = client.get("/api/v1/accounts", headers=demo_h).json()["accounts"]
    personal_accounts = client.get("/api/v1/accounts", headers=personal_h).json()["accounts"]

    demo_ids = {a["id"] for a in demo_accounts}
    personal_ids = {a["id"] for a in personal_accounts}
    assert demo_ids.isdisjoint(personal_ids)

    # Personal NO puede verificar ni registrar transacciones en una cuenta de Demo
    demo_acc_id = demo_accounts[0]["id"]
    assert client.get(f"/api/v1/accounts/{demo_acc_id}/verify", headers=personal_h).status_code == 404

    cross_tx = client.post(
        "/api/v1/transactions",
        headers=personal_h,
        json={
            "tx_type": "expense",
            "account_id": demo_acc_id,
            "amount": "50000",
            "tx_date": "2026-12-01",
            "description": "Intento acceso cruzado",
        },
    )
    assert cross_tx.status_code == 400

    # El rol 'analyst' (solo lectura) puede consultar dashboard y exportar reportes,
    # pero recibe 403 al intentar crear cuentas o transacciones
    assert client.get("/api/v1/dashboard/summary", headers=analyst_h).status_code == 200
    assert (
        client.post(
            "/api/v1/accounts",
            headers=analyst_h,
            json={"name": "No permitido", "account_type": "cash", "initial_balance": "0"},
        ).status_code
        == 403
    )
