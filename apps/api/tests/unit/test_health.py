from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app


def test_health_retorna_ok_e_ambiente() -> None:
    client = TestClient(create_app(Settings(app_env="test")))

    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "env": "test"}


def test_vigia_externo_pode_usar_head() -> None:
    response = TestClient(create_app(Settings(app_env="test"))).head("/health")

    assert (response.status_code, response.content) == (200, b"")
