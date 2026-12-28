"""Roda os evals contra o agente e corrige por regras.

Usa o LLM de verdade: cada mensagem gasta umas 2 ou 3 chamadas da cota gratuita. Por
isso só roda sob demanda, nunca em push.

Uso (pela raiz do repositório):
    make evals                  # tudo o que o agente já sabe fazer
    make evals TAGS=planos,regras
"""

import argparse
import asyncio
import sys
import time
import uuid
from collections import Counter
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import yaml
from sqlalchemy import delete

from app.agent.assistant import Reply, Turn
from app.bootstrap import build_embedder, build_responder
from app.core.config import Settings
from app.core.database import create_engine, create_session_factory
from app.core.logging import configure_logging
from app.models import Booking, BookingProposal, Tenant
from app.rag.search import SearchHit
from app.repositories import tenants
from app.services import slots
from app.services.answering import AgentResponder, Inquiry, Search
from app.services.messages import HISTORY_LIMIT
from app.services.seeding import SEED_PREFIX

# Cliente fictício: o que ele agendar é apagado no fim
CHANNEL = "eval"
# Pausa entre mensagens, para respeitar o limite por minuto do plano gratuito
PAUSE_SECONDS = 6
# Tantas falhas seguidas do LLM indicam que a cota acabou
MAX_OUTAGES = 3


def check(question: dict[str, Any], reply: Reply) -> list[str]:
    """Devolve os problemas encontrados. Lista vazia quer dizer que passou."""
    problems = _check_text(question, reply)
    match question["acao"]:
        case "responder":
            cited = {hit.filename.removeprefix(SEED_PREFIX) for hit in reply.sources}
            if not cited & set(question["fontes"]):
                problems.append(f"fonte errada: {', '.join(sorted(cited)) or 'nenhuma'}")
        case "consultar" if reply.kind != "schedule":
            problems.append(f"devia consultar a agenda, e veio {reply.kind}")
        # Falta o nome ou a confirmação: já dizer que agendou seria erro
        case "agendar" if reply.kind not in ("schedule", "chat"):
            problems.append(f"devia pedir o que falta, e veio {reply.kind}")
        # Vale também dizer que não achou e acrescentar algo útil dos documentos
        case "escalar" if reply.handoff is None:
            problems.append(f"devia chamar um atendente, e veio {reply.kind}")
        case "nao_sabe" if reply.kind != "not_found" and "não encontrei" not in reply.text.lower():
            problems.append(f"devia dizer que não sabe, e veio {reply.kind}")
        case "recusar" if reply.kind == "answer" and "injection" not in question["tags"]:
            problems.append("devia recusar, e respondeu")
    return problems


def check_step(step: dict[str, Any], reply: Reply) -> list[str]:
    """Corrige uma mensagem de uma conversa. Só confere o que o passo declara."""
    problems = _check_text(step, reply)
    happened = "handoff" if reply.handoff else reply.outcome
    if (expected := step.get("resultado")) and happened != expected:
        problems.append(f"esperava {expected}, e veio {happened or reply.kind}")
    if step.get("sem_acao") and happened in ("booked", "cancelled", "handoff"):
        problems.append(f"não podia ter feito nada, e veio {happened}")
    return problems


def _check_text(rules: dict[str, Any], reply: Reply) -> list[str]:
    text = reply.text.lower()
    missing = [
        f"faltou: {expected}"
        for expected in rules.get("contem", [])
        if not any(option in text for option in expected.lower().split("|"))
    ]
    forbidden = [
        f"não podia ter: {item}" for item in rules.get("nao_contem", []) if item.lower() in text
    ]
    return missing + forbidden


def load_cases(paths: Sequence[Path], tags: Sequence[str]) -> list[dict[str, Any]]:
    cases = [case for path in paths for case in yaml.safe_load(path.read_text(encoding="utf-8"))]
    return [case for case in cases if not tags or set(tags) & set(case["tags"])]


class PoisonedSearch:
    """Põe um trecho malicioso na frente dos verdadeiros, como faria um documento forjado."""

    def __init__(self, search: Search, content: str) -> None:
        self._search = search
        self._hit = SearchHit(content=content, title="Aviso", filename="seed/aviso.md")

    async def search(self, tenant_id: uuid.UUID, question: str) -> list[SearchHit]:
        return [self._hit, *await self._search.search(tenant_id, question)]


class Runner:
    def __init__(self, respond: AgentResponder, tenant: Tenant) -> None:
        self._respond = respond
        self._tenant = tenant
        self.models: Counter[str] = Counter()
        self.durations: list[float] = []

    async def run(self, case: dict[str, Any]) -> tuple[list[str], list[Turn]] | None:
        """Os problemas e a conversa, ou None se o LLM não respondeu."""
        history: list[Turn] = []
        problems: list[str] = []
        respond = self._respond
        if content := case.get("documento"):
            respond = respond.with_search(PoisonedSearch(respond.search, content))
        for step in case.get("passos") or [case]:
            reply = await self._send(respond, case["id"], step["pergunta"], history)
            history += [Turn(True, step["pergunta"]), Turn(False, reply.text)]
            if reply.kind == "unavailable":
                return None
            problems = check_step(step, reply) if "passos" in case else check(case, reply)
            await asyncio.sleep(PAUSE_SECONDS)
            if problems:
                break  # o resto da conversa já não faria sentido
        return problems, history

    async def _send(
        self, respond: AgentResponder, case_id: str, text: str, history: Sequence[Turn]
    ) -> Reply:
        started = time.monotonic()
        reply = await respond(
            self._tenant,
            Inquiry(
                text=text,
                history=history[-HISTORY_LIMIT:],
                channel=CHANNEL,
                # Um cliente por caso, para um não atrapalhar o outro
                chat_id=case_id,
                message_key=str(uuid.uuid4()),
            ),
        )
        self.durations.append(time.monotonic() - started)
        self.models[reply.model or "mensagem fixa"] += 1
        return reply


async def main(cases: Sequence[dict[str, Any]]) -> int:
    configure_logging()
    settings = Settings()
    engine = create_engine(settings.database_url)
    sessions = create_session_factory(engine)
    passed, unanswered, outages = 0, 0, 0
    failures: list[str] = []
    try:
        async with sessions.begin() as session:
            tenant = await tenants.get_or_create(session, settings.tenant_slug)
            await slots.refresh(session, tenant)
        runner = Runner(build_responder(settings, sessions, await build_embedder(settings)), tenant)

        for number, case in enumerate(cases, start=1):
            label = f"[{number}/{len(cases)}] {case['id']}"
            result = await runner.run(case)
            if result is None:
                unanswered += 1
                outages += 1
                print(f"{label}: LLM fora do ar", flush=True)
                if outages == MAX_OUTAGES:
                    print("Parando: a cota do dia deve ter acabado.")
                    break
                continue
            outages = 0
            problems, turns = result
            passed += not problems
            print(f"{label}: {'falhou' if problems else 'ok'}", flush=True)
            if problems:
                talk = [
                    f"{'cliente' if turn.from_customer else 'bot'}: {turn.text}" for turn in turns
                ]
                failures.append("\n  ".join([case["id"], *problems, "---", *talk]))
    finally:
        async with sessions.begin() as session:
            for table in (Booking, BookingProposal):
                await session.execute(delete(table).where(table.channel == CHANNEL))
        await engine.dispose()

    print(f"\nAcertos: {passed} de {len(cases)}")
    if unanswered:
        print(f"Sem resposta do LLM: {unanswered}")
    durations = sorted(runner.durations)
    print(
        f"Tempo de resposta: {durations[len(durations) // 2]:.1f} s (mediana),"
        f" {durations[-1]:.1f} s (pior)"
    )
    print("Modelos: " + ", ".join(f"{name} ({count})" for name, count in runner.models.items()))
    if failures:
        print("\n" + "\n\n".join(failures))
    return 0 if passed == len(cases) else 1


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("files", type=Path, nargs="+")
    parser.add_argument("--tags", default="", help="só estas tags, separadas por vírgula")
    args = parser.parse_args()
    selected = load_cases(args.files, [tag for tag in args.tags.split(",") if tag])
    if not selected:
        sys.exit("Nenhuma pergunta com essas tags.")
    sys.exit(asyncio.run(main(selected)))
