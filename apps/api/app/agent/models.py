"""Cadeia de modelos: se um falhar ou ficar sem cota, o próximo assume."""

import logging
import time
from collections.abc import Callable
from typing import Any

from pydantic_ai import ModelResponse
from pydantic_ai.exceptions import ModelAPIError, UserError
from pydantic_ai.messages import ModelMessage
from pydantic_ai.models import Model, ModelRequestParameters, infer_model
from pydantic_ai.models.fallback import FallbackModel
from pydantic_ai.models.wrapper import WrapperModel
from pydantic_ai.settings import ModelSettings

from app.core.telemetry import mark

logger = logging.getLogger(__name__)

COOLDOWN_SECONDS = 60.0
# Sem mais ninguém para responder, o descanso cai para isto
WAKE_AFTER_SECONDS = 5.0
OUT_OF_QUOTA = 429


class RestingModel(WrapperModel):
    """Depois de uma falha, recusa na hora por um tempo, sem chamar o provedor.

    Um modelo sobrecarregado pode levar vários segundos só para dar erro, e cada
    resposta faz umas 2 chamadas. Sem o descanso, o cliente esperaria por essa falha
    em todas elas antes de a reserva assumir.
    """

    def __init__(self, wrapped: Model, clock: Callable[[], float] = time.monotonic) -> None:
        super().__init__(wrapped)
        self._clock = clock
        self._resting_until = 0.0
        self._failed_at = 0.0
        self._out_of_quota = False

    @property
    def can_wake(self) -> bool:
        """Lentidão e sobrecarga passam em segundos; cota esgotada não adianta insistir."""
        now = self._clock()
        return (
            now < self._resting_until
            and not self._out_of_quota
            and now - self._failed_at >= WAKE_AFTER_SECONDS
        )

    def wake(self) -> None:
        self._resting_until = 0.0

    async def request(
        self,
        messages: list[ModelMessage],
        model_settings: ModelSettings | None,
        model_request_parameters: ModelRequestParameters,
    ) -> ModelResponse:
        if self._clock() < self._resting_until:
            raise ModelAPIError(self.model_name, "em descanso depois de uma falha")
        try:
            return await super().request(messages, model_settings, model_request_parameters)
        except ModelAPIError as error:
            self._failed_at = self._clock()
            self._resting_until = self._failed_at + COOLDOWN_SECONDS
            self._out_of_quota = getattr(error, "status_code", None) == OUT_OF_QUOTA
            reason = str(getattr(error, "status_code", None) or type(error).__name__)
            mark(f"modelo falhou: {self.model_name}", motivo=reason)
            logger.warning(
                "%s falhou (%s), em descanso por %d s",
                self.model_name,
                reason,
                COOLDOWN_SECONDS,
            )
            raise


class LastResort(WrapperModel):
    """Fica no fim da cadeia e acorda um modelo em descanso, em vez de desistir.

    Pular um modelo lento só ajuda enquanto outro responde. Se todos falharam, é melhor
    o cliente esperar do que receber uma desculpa sem ninguém ter tentado.
    """

    def __init__(self, resting: RestingModel) -> None:
        super().__init__(resting)
        self._resting = resting

    async def request(
        self,
        messages: list[ModelMessage],
        model_settings: ModelSettings | None,
        model_request_parameters: ModelRequestParameters,
    ) -> ModelResponse:
        if not self._resting.can_wake:
            raise ModelAPIError(self.model_name, "não vale tentar de novo agora")
        self._resting.wake()
        return await super().request(messages, model_settings, model_request_parameters)


def build_model(names: str) -> Model:
    """Monta a cadeia a partir de "provedor:modelo,provedor:modelo".

    As chaves vêm do ambiente, com o nome que cada provedor usa (GEMINI_API_KEY,
    GROQ_API_KEY, OPENROUTER_API_KEY). Quem não tem chave fica fora da cadeia.
    """
    models = []
    for name in filter(None, (item.strip() for item in names.split(","))):
        try:
            models.append(_without_retries(infer_model(name)))
        except UserError as error:
            logger.warning("%s fora da cadeia: %s", name, error)
    if not models:
        raise UserError("Nenhum modelo de LLM disponível. Confira as chaves no .env.")
    return chain(*models)


def _without_retries(model: Model) -> Model:
    # As bibliotecas do Groq e do OpenRouter tentam de novo sozinhas e chegam a esperar
    # 20 s quando a cota do minuto acaba. Melhor falhar logo e passar para o próximo.
    client: Any = getattr(model, "client", None)
    if hasattr(client, "max_retries"):
        client.max_retries = 0
    return model


def chain(*models: Model, clock: Callable[[], float] = time.monotonic) -> Model:
    # O último não descansa: não há quem assuma, então vale sempre tentar
    *others, last = models
    if not others:
        return last
    resting = [RestingModel(model, clock) for model in others]
    return FallbackModel(*resting, last, *(LastResort(model) for model in resting))
