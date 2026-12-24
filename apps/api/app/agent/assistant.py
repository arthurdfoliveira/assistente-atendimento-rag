"""O agente que responde às perguntas dos clientes."""

import asyncio
import logging
import re
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field
from pydantic_ai import Agent, ModelRetry, RunContext, UsageLimits
from pydantic_ai.exceptions import (
    AgentRunError,
    FallbackExceptionGroup,
    ModelAPIError,
    UnexpectedModelBehavior,
    UsageLimitExceeded,
)
from pydantic_ai.messages import (
    ModelMessage,
    ModelRequest,
    ModelResponse,
    TextPart,
    UserPromptPart,
)
from pydantic_ai.models import Model

from app.agent.grounding import unsupported_figures
from app.agent.prompt import build_instructions, describe_moment
from app.rag.search import SearchHit
from app.schemas.business import BusinessConfig

logger = logging.getLogger(__name__)

ReplyKind = Literal["answer", "not_found", "chat", "unavailable"]
Search = Callable[[str], Awaitable[Sequence[SearchHit]]]

# Mensagens fixas, para quando não dá para confiar em uma resposta do LLM
UNVERIFIED = (
    "Não encontrei essa informação com segurança, então prefiro não arriscar."
    " Confirme com a nossa equipe, por favor."
)
UNAVAILABLE = "Estou com um problema para responder agora. Tente de novo daqui a alguns minutos."

# Uma resposta normal usa 2 chamadas (buscar, responder). O limite impede que um
# laço do modelo gaste a cota do dia.
MAX_REQUESTS = 6
TIMEOUT_SECONDS = 40
# No plano gratuito, a sobrecarga costuma durar segundos. Vale uma segunda tentativa
# antes de dizer ao cliente que não dá para responder.
ATTEMPTS = 2
PAUSE_SECONDS = 5.0
SOURCE_LINE = re.compile(r"^\W*fontes?\W*:.*$", re.IGNORECASE | re.MULTILINE)


@dataclass(frozen=True)
class Turn:
    """Uma mensagem anterior da conversa."""

    from_customer: bool
    text: str


@dataclass(frozen=True)
class Reply:
    text: str
    kind: ReplyKind
    sources: tuple[SearchHit, ...] = ()
    model: str | None = None


class Draft(BaseModel):
    """O que o modelo devolve, antes da conferência."""

    kind: Literal["answer", "not_found", "chat"]
    text: str = Field(min_length=1, max_length=1500, description="Mensagem para o cliente")
    sources: list[int] = Field(default=[], description="Números dos trechos usados")


@dataclass
class Deps:
    business: BusinessConfig
    now: datetime
    search: Search
    # O que o cliente já disse: números daqui podem ser repetidos (idade, horário)
    customer_texts: list[str]
    found: list[SearchHit] = field(default_factory=list)
    searched: bool = False


agent = Agent(deps_type=Deps, output_type=Draft, retries=2)


@agent.instructions
def instructions(ctx: RunContext[Deps]) -> str:
    return build_instructions(ctx.deps.business, ctx.deps.now)


@agent.tool
async def search_documents(ctx: RunContext[Deps], query: str) -> str:
    """Procura nos documentos do negócio e devolve os trechos mais próximos, numerados.

    Args:
        query: O que procurar, em uma frase completa. Se a mensagem do cliente depender
            do que foi dito antes ("e o outro?"), inclua o assunto.
    """
    deps = ctx.deps
    deps.searched = True
    lines = []
    for hit in await deps.search(query):
        if hit not in deps.found:
            deps.found.append(hit)
        lines.append(f'<trecho numero="{deps.found.index(hit) + 1}">\n{hit.content}\n</trecho>')
    return "\n".join(lines) or "Nenhum trecho encontrado."


@agent.output_validator
def check_grounding(ctx: RunContext[Deps], draft: Draft) -> Draft:
    """Barra a resposta que não se apoia nos documentos. O modelo tem de refazer."""
    deps = ctx.deps
    if draft.kind != "chat" and not deps.searched:
        raise _redo("sem busca", "Use search_documents antes de responder.")

    cited = [deps.found[number - 1] for number in draft.sources if 0 < number <= len(deps.found)]
    if draft.kind == "answer" and (not cited or len(cited) != len(draft.sources)):
        raise _redo(
            "sem fonte válida",
            "Informe em `sources` os números dos trechos usados, como apareceram na busca."
            " Se nenhum responde, use not_found.",
        )

    # Vale também para "chat" e "not_found": sem isso, bastaria o modelo errar o tipo
    # para uma informação sem fonte passar.
    moment = " ".join(describe_moment(deps.now).values())
    invented = unsupported_figures(
        draft.text,
        sources=[hit.content for hit in cited],
        conversation=[*deps.customer_texts, moment],
    )
    if invented:
        raise _redo(
            "número fora da fonte",
            f"Estes números não estão nos trechos citados: {', '.join(invented)}. Use só os que"
            " aparecem neles e cite o trecho de onde saíram, ou use not_found.",
        )
    return draft


def _redo(reason: str, instruction: str) -> ModelRetry:
    # Só a categoria vai para o log: o texto pode repetir o que o cliente escreveu
    logger.info("resposta refeita: %s", reason)
    return ModelRetry(instruction)


class Assistant:
    def __init__(self, model: Model) -> None:
        self._model = model

    async def reply(
        self,
        question: str,
        history: Sequence[Turn],
        business: BusinessConfig,
        search: Search,
        now: datetime | None = None,
    ) -> Reply:
        """Nunca levanta erro do LLM: na dúvida, devolve uma mensagem fixa."""
        for attempt in range(1, ATTEMPTS + 1):
            reply = await self._try_reply(question, history, business, search, now)
            if reply.kind != "unavailable" or attempt == ATTEMPTS:
                break
            await asyncio.sleep(PAUSE_SECONDS)
        return reply

    async def _try_reply(
        self,
        question: str,
        history: Sequence[Turn],
        business: BusinessConfig,
        search: Search,
        now: datetime | None,
    ) -> Reply:
        deps = Deps(
            business=business,
            now=now or datetime.now(business.zone),
            search=search,
            customer_texts=[turn.text for turn in history if turn.from_customer] + [question],
        )
        try:
            result = await agent.run(
                question,
                model=self._model,
                deps=deps,
                message_history=_to_messages(history),
                usage_limits=UsageLimits(request_limit=MAX_REQUESTS),
                model_settings={"timeout": 10},
                timeout=TIMEOUT_SECONDS,
            )
        except (FallbackExceptionGroup, ModelAPIError, TimeoutError) as error:
            logger.error("nenhum modelo respondeu: %s", _describe(error))
            return Reply(UNAVAILABLE, "unavailable")
        except (UnexpectedModelBehavior, UsageLimitExceeded) as error:
            # Errou de novo depois de avisado: melhor não enviar
            logger.warning("resposta barrada na conferência: %s", type(error).__name__)
            return Reply(UNVERIFIED, "not_found")
        except AgentRunError as error:
            logger.error("falha do agente: %s", _describe(error))
            return Reply(UNAVAILABLE, "unavailable")

        draft = result.output
        sources = tuple(dict.fromkeys(deps.found[number - 1] for number in draft.sources))
        text = SOURCE_LINE.sub("", draft.text).replace("**", "").strip()
        if draft.kind == "answer":
            titles = dict.fromkeys(hit.title for hit in sources)
            text += f"\n\nFonte: {', '.join(titles)}"
        else:
            sources = ()
        return Reply(text, draft.kind, sources, result.response.model_name)


def _to_messages(history: Sequence[Turn]) -> list[ModelMessage]:
    return [
        ModelRequest(parts=[UserPromptPart(turn.text)])
        if turn.from_customer
        else ModelResponse(parts=[TextPart(turn.text)])
        for turn in history
    ]


def _describe(error: BaseException) -> str:
    """Resumo para o log. Sem o corpo do erro, que pode repetir a conversa."""
    if isinstance(error, BaseExceptionGroup):
        return "; ".join(_describe(inner) for inner in error.exceptions)
    status = getattr(error, "status_code", None)
    name = getattr(error, "model_name", None)
    return " ".join(str(part) for part in (type(error).__name__, name, status) if part)
