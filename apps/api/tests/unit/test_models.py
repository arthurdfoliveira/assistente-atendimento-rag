import pytest
from pydantic_ai import Agent, ModelHTTPError, ModelResponse, TextPart
from pydantic_ai.exceptions import FallbackExceptionGroup
from pydantic_ai.messages import ModelMessage
from pydantic_ai.models.fallback import FallbackModel
from pydantic_ai.models.function import AgentInfo, FunctionModel

from app.agent.models import COOLDOWN_SECONDS, RestingModel, chain


class Counter:
    """Modelo falso que conta as chamadas e falha enquanto `broken`."""

    def __init__(self, name: str, broken: bool = False) -> None:
        self.calls = 0
        self.broken = broken
        self.name = name
        self.model = FunctionModel(self._answer, model_name=name)

    async def _answer(self, messages: list[ModelMessage], info: AgentInfo) -> ModelResponse:
        self.calls += 1
        if self.broken:
            raise ModelHTTPError(503, self.name)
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
