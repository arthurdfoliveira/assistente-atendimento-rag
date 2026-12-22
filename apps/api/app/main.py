"""Ponto de entrada da API.

`create_app` é uma fábrica: cada chamada monta um app novo com a configuração
recebida. Os testes usam isso para criar apps isolados, sem estado global.
"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import httpx2
from fastapi import FastAPI
from pydantic import BaseModel

from app.bootstrap import build_channels, open_queue
from app.core.config import Settings, get_settings
from app.core.logging import configure_logging
from app.routers import webhooks


class HealthResponse(BaseModel):
    status: str
    env: str


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings: Settings = app.state.settings
    # Um cliente HTTP para o app inteiro: reaproveita conexões em vez de abrir
    # uma por requisição, e é fechado direito quando o servidor para.
    async with httpx2.AsyncClient(timeout=10) as http:
        channels = build_channels(settings, http)
        async with open_queue(settings, channels) as queue:
            app.state.channels = channels
            app.state.queue = queue
            yield


def create_app(settings: Settings | None = None) -> FastAPI:
    configure_logging()
    settings = settings or get_settings()

    app = FastAPI(title="Assistente de atendimento", version="0.1.0", lifespan=lifespan)
    app.state.settings = settings
    app.include_router(webhooks.router)

    @app.get("/health", response_model=HealthResponse, tags=["infra"])
    async def health() -> HealthResponse:
        """Responde se o processo está de pé. Não toca em banco nem Redis."""
        return HealthResponse(status="ok", env=settings.app_env)

    return app


app = create_app()
