"""Fixtures aisladas en memoria para Pytest en FINTRACK."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from fintrack.api.main import create_app
from fintrack.config import Settings
from fintrack.database import get_session_factory, init_db
from fintrack.seed import seed_demo_data


@pytest.fixture()
def test_settings(tmp_path) -> Settings:
    return Settings(
        env="test",
        database_url="sqlite:///:memory:",
        jwt_secret="fintrack-test-secret-key-with-at-least-32-characters",
        password_hash_iterations=10_000,
        receipts_dir=str(tmp_path / "receipts"),
    )


@pytest.fixture()
def db_session(test_settings: Settings):
    init_db(test_settings)
    db = get_session_factory()()
    seed_demo_data(db)
    try:
        yield db
    finally:
        db.close()


@pytest.fixture()
def client(test_settings: Settings):
    app = create_app(test_settings)
    with TestClient(app) as tc:
        yield tc


def auth_headers(client: TestClient, username: str, password: str) -> dict[str, str]:
    res = client.post("/api/v1/auth/login", json={"username": username, "password": password})
    assert res.status_code == 200, f"Login fallido para {username}: {res.text}"
    return {"Authorization": f"Bearer {res.json()['access_token']}"}
