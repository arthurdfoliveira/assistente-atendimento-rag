"""Ponto de entrada da API.

`create_app` é uma fábrica: cada chamada monta um app novo com a configuração
recebida. Os testes usam isso para criar apps isolados, sem estado global.
"""

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import httpx2
from fastapi import FastAPI
from pydantic import BaseModel

from app.bootstrap import build_channels, open_queue
from app.core.config import Settings, get_settings
from app.core.database import create_engine, create_session_factory, migrate
from app.core.logging import configure_logging
from app.core.telemetry import configure_telemetry
from app.queue.arq import create_redis
from app.routers import (
    attendance,
    auth,
    bookings,
    bot,
    brand,
    chat,
    conversations,
    documents,
    overview,
    webhooks,
)


class HealthResponse(BaseModel):
    status: str
    env: str


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    settings: Settings = app.state.settings
    # Um cliente HTTP para o app inteiro: reaproveita conexões em vez de abrir
    # uma por requisição, e é fechado direito quando o servidor para.
    engine = create_engine(settings.database_url)
    redis = create_redis(settings.redis_url)
    try:
        if settings.migrate_on_start:
            await asyncio.to_thread(migrate, settings.database_url)
        async with httpx2.AsyncClient(timeout=10) as http:
            channels = build_channels(settings, http)
            async with open_queue(settings, channels, redis) as queue:
                app.state.channels = channels
                app.state.queue = queue
                app.state.redis = redis
                app.state.sessions = create_session_factory(engine)
                yield
    finally:
        await redis.aclose()
        await engine.dispose()


def create_app(settings: Settings | None = None) -> FastAPI:
    configure_logging()
    settings = settings or get_settings()
    configure_telemetry(settings, "api")

    in_production = settings.app_env == "production"
    app = FastAPI(
        title="Assistente de atendimento",
        version="0.1.0",
        lifespan=lifespan,
        # A documentação interativa é ótima em desenvolvimento e um mapa para atacantes
        openapi_url=None if in_production else "/openapi.json",
        # O nome da função vira o nome no cliente do front: curto e estável
        generate_unique_id_function=lambda route: route.name,
    )
    app.state.settings = settings
    for module in (
        webhooks,
        brand,
        chat,
        auth,
        overview,
        conversations,
        attendance,
        bookings,
        documents,
        bot,
    ):
        app.include_router(module.router)

    # HEAD: é o que os serviços que vigiam se o site está no ar costumam usar
    @app.head("/health", include_in_schema=False)
    @app.get("/health", response_model=HealthResponse, tags=["infra"])
    async def health() -> HealthResponse:
        """Responde se o processo está de pé. Não toca em banco nem Redis."""
        return HealthResponse(status="ok", env=settings.app_env)

    return app


app = create_app()
