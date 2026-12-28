import pytest
from pydantic_ai import Agent, ModelHTTPError, ModelResponse, TextPart
from pydantic_ai.exceptions import FallbackExceptionGroup, UserError
from pydantic_ai.messages import ModelMessage
from pydantic_ai.models.fallback import FallbackModel
from pydantic_ai.models.function import AgentInfo, FunctionModel
from pydantic_ai.models.groq import GroqModel

from app.agent.models import (
    COOLDOWN_SECONDS,
    WAKE_AFTER_SECONDS,
    RestingModel,
    build_model,
    chain,
)


class Counter:
    """Modelo falso que conta as chamadas e falha enquanto `broken`."""

    def __init__(self, name: str, broken: bool = False, status: int = 503) -> None:
        self.calls = 0
        self.status = status
        self.broken = broken
        self.name = name
        self.model = FunctionModel(self._answer, model_name=name)

    async def _answer(self, messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        self.calls += 1
        if self.broken:
            raise ModelHTTPError(self.status, self.name)
        return ModelResponse(parts=[TextPart(self.name)])


async def test_modelo_que_falhou_e_pulado_ate_o_fim_do_descanso() -> None:
    now = 100.0
    main, backup = Counter("principal", broken=True), Counter("reserva")
    agent = Agent(FallbackModel(RestingModel(main.model, clock=lambda: now), backup.model))

    assert (await agent.run("oi")).output == "reserva"
    assert (await agent.run("oi")).output == "reserva"
    assert main.calls == 1  # na segunda vez nem tentou

    main.broken = False
    now += COOLDOWN_SECONDS + 1
    assert (await agent.run("oi")).output == "principal"


async def test_o_ultimo_da_cadeia_e_sempre_tentado() -> None:
    main, backup = Counter("principal", broken=True), Counter("reserva", broken=True)
    agent = Agent(chain(main.model, backup.model))

    for _ in range(2):
        with pytest.raises(FallbackExceptionGroup):
            await agent.run("oi")

    assert (main.calls, backup.calls) == (1, 2)


async def test_se_todos_falharam_acorda_quem_estava_em_descanso() -> None:
    now = 100.0
    main, backup = Counter("principal", broken=True), Counter("reserva")
    agent = Agent(chain(main.model, backup.model, clock=lambda: now))
    assert (await agent.run("oi")).output == "reserva"

    # A lentidão do principal passou, mas a reserva ficou sem cota
    main.broken, backup.broken, backup.status = False, True, 429
    now += WAKE_AFTER_SECONDS

    assert (await agent.run("oi")).output == "principal"
    # Quem voltou a responder não descansa mais, e vira o primeiro de novo
    assert (await agent.run("oi")).output == "principal"
    assert backup.calls == 2


async def test_quem_ficou_sem_cota_nao_e_acordado() -> None:
    now = 100.0
    main = Counter("principal", broken=True, status=429)
    backup = Counter("reserva", broken=True)
    agent = Agent(chain(main.model, backup.model, clock=lambda: now))

    for _ in range(2):
        with pytest.raises(FallbackExceptionGroup):
            await agent.run("oi")
        now += WAKE_AFTER_SECONDS

    assert main.calls == 1


def test_modelo_sem_chave_fica_fora_da_cadeia(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    monkeypatch.setenv("GEMINI_API_KEY", "falsa")

    model = build_model("groq:openai/gpt-oss-20b, google:gemini-3.5-flash-lite,")

    assert model.model_name == "gemini-3.5-flash-lite"


def test_sem_nenhuma_chave_o_erro_e_claro(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("GROQ_API_KEY", raising=False)

    with pytest.raises(UserError, match=r"Confira as chaves no \.env"):
        build_model("groq:openai/gpt-oss-20b")


def test_provedor_nao_espera_para_tentar_de_novo_sozinho(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GROQ_API_KEY", "falsa")

    model = build_model("groq:openai/gpt-oss-20b")

    assert isinstance(model, GroqModel)
    assert model.client.max_retries == 0
