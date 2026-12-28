"""Resultado dos evals: a nota por assunto, em arquivo e em tabela.

A tabela do README sai do arquivo salvo, e um teste confere que as duas batem. Assim
ninguém copia número à mão.

Uso (pela raiz do repositório):
    make evals-readme RESULTADO=evals/resultados/2026-12-28.json
"""

import argparse
import re
import sys
from collections.abc import Sequence
from pathlib import Path
from typing import Literal

from pydantic import BaseModel

README = Path(__file__).parents[3] / "README.md"
BLOCK = re.compile(r"(?s)<!-- evals:(\S+) -->\n.*?<!-- /evals -->")
SET_NAMES = {
    "novas": "Perguntas novas",
    "perguntas": "Perguntas conhecidas",
    "conversas": "Conversas com várias mensagens",
    "ataques": "Tentativas de manipular o bot",
}

# "sem_resposta": a IA gratuita falhou ou a cota acabou. Não é erro do bot, mas aparece
Outcome = Literal["acertou", "errou", "sem_resposta"]


class CaseResult(BaseModel):
    id: str
    conjunto: str
    assunto: str
    resultado: Outcome
    problemas: list[str] = []


class EvalRun(BaseModel):
    data: str
    versao: str
    modelos: dict[str, int]
    tempo_mediano: float
    tempo_pior: float
    casos: list[CaseResult]


def score(cases: Sequence[CaseResult]) -> str:
    """Ex.: `18/20 (90%)`. A porcentagem é sobre o que a IA chegou a responder."""
    passed = sum(case.resultado == "acertou" for case in cases)
    answered = sum(case.resultado != "sem_resposta" for case in cases)
    # Arredonda para baixo: 99,6% não pode virar 100%
    return f"{passed}/{answered} ({100 * passed // answered}%)" if answered else "sem nota"


def markdown(run: EvalRun) -> str:
    def table(header: str, groups: dict[str, list[CaseResult]]) -> list[str]:
        rows = [
            f"| {name} | {score(cases)} | {sum(c.resultado == 'sem_resposta' for c in cases)} |"
            for name, cases in groups.items()
        ]
        return [f"| {header} | Acertos | IA sem resposta |", "| --- | --- | --- |", *rows]

    sets: dict[str, list[CaseResult]] = {}
    topics: dict[str, list[CaseResult]] = {}
    for case in run.casos:
        sets.setdefault(SET_NAMES.get(case.conjunto, case.conjunto), []).append(case)
        topics.setdefault(case.assunto, []).append(case)
    order = list(SET_NAMES.values())
    ordered = sorted(sets.items(), key=lambda item: (*order, item[0]).index(item[0]))
    models = ", ".join(
        f"{name} ({count})" for name, count in sorted(run.modelos.items(), key=lambda m: -m[1])
    )
    return "\n".join(
        [
            *table("Conjunto", dict(ordered)),
            "",
            f"Rodada de {run.data}, versão `{run.versao}`. Tempo de resposta:"
            f" {_seconds(run.tempo_mediano)} (mediana) e {_seconds(run.tempo_pior)} (pior).",
            f"Respostas por modelo: {models}.",
            "",
            "<details><summary>Acertos por assunto</summary>",
            "",
            *table("Assunto", dict(sorted(topics.items()))),
            "",
            "</details>",
        ]
    )


def _seconds(value: float) -> str:
    return f"{value:.1f}".replace(".", ",") + " s"


def readme_block(name: str, run: EvalRun) -> str:
    return f"<!-- evals:{name} -->\n{markdown(run)}\n<!-- /evals -->"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("result", type=Path, help="arquivo de evals/resultados")
    path: Path = parser.parse_args().result
    run = EvalRun.model_validate_json(path.read_text(encoding="utf-8"))
    text = README.read_text(encoding="utf-8")
    if not BLOCK.search(text):
        print("Erro: o README não tem o bloco dos evals.", file=sys.stderr)
        return 1
    README.write_text(BLOCK.sub(lambda _: readme_block(path.name, run), text), encoding="utf-8")
    print(f"README atualizado com {path.name}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
