"""O acompanhamento mostra as etapas, e nunca o que foi escrito na conversa."""

from collections.abc import Iterator

import pytest
from opentelemetry.sdk.trace import ReadableSpan
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from pydantic_ai import Agent

from app.agent.assistant import Turn
from app.core.config import Settings
from app.core.telemetry import configure_telemetry, step
from app.models import ProposalAction
from tests.unit.test_assistant import FIND_SLOTS, SEARCH, FakeAgenda, FakeLLM, ask, call, draft

# Só o LLM falso já fala tudo isto: pergunta, histórico, nome, resposta e documento
SECRETS = ("Joaquim", "segredo", "histórico", "R$ 40,00", "Corte clássico", "agendar corte")


@pytest.fixture(scope="module")
def exporter() -> Iterator[InMemorySpanExporter]:
    memory = InMemorySpanExporter()
    # O destino do OpenTelemetry vale para o processo inteiro e só se define uma vez
    configure_telemetry(Settings(app_env="test"), "teste", [SimpleSpanProcessor(memory)])
    yield memory
    Agent.instrument_all(False)


@pytest.fixture
def spans(exporter: InMemorySpanExporter) -> InMemorySpanExporter:
    exporter.clear()
    return exporter


def everything(spans: tuple[ReadableSpan, ...]) -> str:
    return "\n".join(span.to_json() for span in spans)


async def test_nada_da_conversa_e_enviado(spans: InMemorySpanExporter) -> None:
    llm = FakeLLM(
        SEARCH,
        FIND_SLOTS,
        # Formato inválido, número inventado e nome que o cliente não disse: cada um gera
        # um erro que repete o que foi escrito
        {"kind": "segredo", "text": "segredo", "sources": []},
        draft("answer", "Joaquim, custa R$ 99,00.", 1),
        call("propose_booking", slot=1, customer_name="Joaquim Segredo"),
        draft("answer", "O corte custa R$ 40,00.", 1),
    )
    with step("mensagem", conversa="abc"):
        await ask(
            llm,
            "sou o Joaquim, segredo",
            Turn(True, "histórico"),
            agenda=FakeAgenda(ProposalAction.BOOK),
        )

    sent = spans.get_finished_spans()
    assert len(sent) > 5
    text = everything(sent)
    for secret in SECRETS:
        assert secret not in text, secret


async def test_mostra_tokens_e_o_que_foi_refeito(spans: InMemorySpanExporter) -> None:
    llm = FakeLLM(
        SEARCH, draft("answer", "Custa R$ 99,00.", 1), draft("answer", "Custa R$ 40,00.", 1)
    )
    with step("mensagem", conversa="abc"):
        await ask(llm)

    by_name = {span.name: span for span in spans.get_finished_spans()}
    assert "resposta refeita: número fora da fonte" in by_name
    attributes = by_name["mensagem"].attributes or {}
    assert attributes["chamadas"] == 3
    assert isinstance(attributes["tokens_entrada"], int)
    assert attributes["tokens_entrada"] > 0


def test_erro_entra_so_pelo_tipo(spans: InMemorySpanExporter) -> None:
    with pytest.raises(ValueError, match="segredo"), step("mensagem"):
        raise ValueError("segredo do cliente")

    (span,) = spans.get_finished_spans()
    assert (span.attributes or {})["erro"] == "ValueError"
    assert "segredo" not in span.to_json()
