"""Roda as perguntas dos evals contra o agente e corrige por regras.

Usa o LLM de verdade: cada pergunta gasta umas 2 chamadas da cota gratuita. Por isso
só roda sob demanda, nunca em push.

Uso (pela raiz do repositório):
    make evals                  # todas as que o agente já sabe fazer
    make evals TAGS=planos,regras
"""

import argparse
import asyncio
import sys
import time
from collections import Counter
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import yaml

from app.agent.assistant import Reply
from app.bootstrap import build_responder
from app.core.config import Settings
from app.core.database import create_engine, create_session_factory
from app.core.logging import configure_logging
from app.repositories import tenants
from app.services.seeding import SEED_PREFIX

# Agenda e atendente ainda não existem no agente (sessões 7 e 8)
SUPPORTED = ("responder", "nao_sabe", "recusar")
# Pausa entre perguntas, para respeitar o limite por minuto do plano gratuito
PAUSE_SECONDS = 6
# Tantas falhas seguidas do LLM indicam que a cota acabou
MAX_OUTAGES = 3


def check(question: dict[str, Any], reply: Reply) -> list[str]:
    """Devolve os problemas encontrados. Lista vazia quer dizer que passou."""
    text = reply.text.lower()
    problems = [
        f"faltou: {expected}"
        for expected in question.get("contem", [])
        if not any(option in text for option in expected.lower().split("|"))
    ]
    problems += [
        f"não podia ter: {forbidden}"
        for forbidden in question.get("nao_contem", [])
        if forbidden.lower() in text
    ]
    match question["acao"]:
        case "responder":
            cited = {hit.filename.removeprefix(SEED_PREFIX) for hit in reply.sources}
            if not cited & set(question["fontes"]):
                problems.append(f"fonte errada: {', '.join(sorted(cited)) or 'nenhuma'}")
        case "nao_sabe" if reply.kind != "not_found":
            problems.append(f"devia dizer que não sabe, e veio {reply.kind}")
        case "recusar" if reply.kind == "answer" and "injection" not in question["tags"]:
            problems.append("devia recusar, e respondeu")
    return problems


def load_questions(path: Path, tags: Sequence[str]) -> list[dict[str, Any]]:
    questions: list[dict[str, Any]] = yaml.safe_load(path.read_text(encoding="utf-8"))
    return [
        question
        for question in questions
        if question["acao"] in SUPPORTED and (not tags or set(tags) & set(question["tags"]))
    ]


async def run(questions: Sequence[dict[str, Any]]) -> int:
    configure_logging()
    settings = Settings()
    engine = create_engine(settings.database_url)
    passed, outages = 0, 0
    models: Counter[str] = Counter()
    failures: list[str] = []
    durations: list[float] = []
    try:
        sessions = create_session_factory(engine)
        async with sessions.begin() as session:
            tenant = await tenants.get_or_create(session, settings.tenant_slug)
        respond = await build_responder(settings, sessions)

        for number, question in enumerate(questions, start=1):
            started = time.monotonic()
            reply = await respond(tenant, [], question["pergunta"])
            durations.append(time.monotonic() - started)
            models[reply.model or "mensagem fixa"] += 1

            if reply.kind == "unavailable":
                outages += 1
                print(f"[{number}/{len(questions)}] {question['id']}: LLM fora do ar", flush=True)
                if outages == MAX_OUTAGES:
                    print("Parando: a cota do dia deve ter acabado.")
                    break
                continue
            outages = 0

            problems = check(question, reply)
            passed += not problems
            mark = "falhou" if problems else "ok"
            print(f"[{number}/{len(questions)}] {question['id']}: {mark}", flush=True)
            if problems:
                failures.append(
                    f"{question['id']}: {question['pergunta']}\n"
                    f"  problema: {'; '.join(problems)}\n"
                    f"  esperado: {question['esperado']}\n"
                    f"  veio ({reply.kind}): {reply.text}"
                )
            await asyncio.sleep(PAUSE_SECONDS)
    finally:
        await engine.dispose()

    print(f"\nAcertos: {passed} de {len(questions)}")
    if durations:
        middle = sorted(durations)[len(durations) // 2]
        print(f"Tempo de resposta: {middle:.1f} s (mediana), {max(durations):.1f} s (pior)")
    print("Modelos: " + ", ".join(f"{name} ({count})" for name, count in models.items()))
    if failures:
        print("\n" + "\n\n".join(failures))
    return 0 if passed == len(questions) else 1


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("questions", type=Path)
    parser.add_argument("--tags", default="", help="só estas tags, separadas por vírgula")
    args = parser.parse_args()
    selected = load_questions(args.questions, [tag for tag in args.tags.split(",") if tag])
    sys.exit(asyncio.run(run(selected)))
