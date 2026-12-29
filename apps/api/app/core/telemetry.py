"""Acompanhamento de cada resposta: etapas, tempo, modelo e tokens.

O resto do código usa só o OpenTelemetry, que é um padrão aberto e não faz nada enquanto
ninguém o configura. Só este arquivo sabe que o destino é o Logfire.

Conversa é dado pessoal: nada do que o cliente ou o bot escrevem pode sair daqui.
"""

from collections.abc import Iterator, Sequence
from contextlib import contextmanager

import logfire
from opentelemetry import trace
from opentelemetry.sdk.trace import SpanProcessor
from opentelemetry.trace import Span, StatusCode
from opentelemetry.util.types import AttributeValue
from pydantic_ai import Agent
from pydantic_ai.models.instrumented import InstrumentationSettings

from app.core.config import Settings

tracer = trace.get_tracer("app")


def configure_telemetry(
    settings: Settings, service: str, processors: Sequence[SpanProcessor] | None = None
) -> None:
    # Um teste nunca envia nada, mesmo que alguém tenha a chave no ambiente
    token = settings.logfire_token if settings.app_env != "test" else None
    if token is None and processors is None:
        return
    logfire.configure(
        service_name=service,
        environment=settings.app_env,
        token=token.get_secret_value() if token else None,
        send_to_logfire=token is not None,
        additional_span_processors=processors,
        console=False,
        # Sem isto, o Logfire tentaria ler os argumentos das funções para montar os textos
        inspect_arguments=False,
    )
    Agent.instrument_all(
        InstrumentationSettings(
            include_content=False,
            include_binary_content=False,
            include_model_request_parameters=False,
        )
    )


@contextmanager
def step(name: str, **attributes: AttributeValue) -> Iterator[Span]:
    """Uma etapa da resposta. O erro entra só pelo tipo: o texto dele pode citar a conversa."""
    with tracer.start_as_current_span(
        name, attributes=attributes, record_exception=False, set_status_on_exception=False
    ) as span:
        try:
            yield span
        except Exception as error:
            span.set_attribute("erro", type(error).__name__)
            span.set_status(StatusCode.ERROR)
            raise


def mark(name: str, **attributes: AttributeValue) -> None:
    """Registra que algo aconteceu, sem duração."""
    tracer.start_span(name, attributes=attributes).end()


def describe(**attributes: AttributeValue | None) -> None:
    """Acrescenta informação à etapa em andamento. O que for None fica de fora."""
    trace.get_current_span().set_attributes(
        {name: value for name, value in attributes.items() if value is not None}
    )
