"""Ponto de entrada da API.

`create_app` é uma fábrica: cada chamada monta um app novo com a configuração
recebida. Os testes usam isso para criar apps isolados, sem estado global.
"""

from fastapi import FastAPI
from pydantic import BaseModel

from app.core.config import Settings, get_settings


class HealthResponse(BaseModel):
    status: str
    env: str


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    app = FastAPI(title="Assistente de atendimento", version="0.1.0")

    @app.get("/health", response_model=HealthResponse, tags=["infra"])
    async def health() -> HealthResponse:
        """Responde se o processo está de pé. Não toca em banco nem Redis."""
        return HealthResponse(status="ok", env=settings.app_env)

    return app


app = create_app()
