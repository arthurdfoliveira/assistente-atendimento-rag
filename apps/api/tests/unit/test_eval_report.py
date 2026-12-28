from pathlib import Path

import pytest

from scripts.eval_report import BLOCK, README, CaseResult, EvalRun, Outcome, markdown, readme_block
from scripts.run_evals import load_cases

EVALS = README.parent / "evals"


def cases(*outcomes: Outcome, conjunto: str = "novas", assunto: str = "planos") -> list[CaseResult]:
    return [
        CaseResult(id=str(n), conjunto=conjunto, assunto=assunto, resultado=outcome)
        for n, outcome in enumerate(outcomes)
    ]


def make_run(casos: list[CaseResult]) -> EvalRun:
    return EvalRun(
        data="2027-01-04",
        versao="abc1234",
        modelos={"b": 1, "a": 9},
        tempo_mediano=2.25,
        tempo_pior=11,
        casos=casos,
    )


def test_tabela_separa_erro_de_falta_de_resposta() -> None:
    text = markdown(
        make_run(
            [
                *cases("acertou", "acertou", conjunto="ataques", assunto="ataque"),
                *cases("acertou", "acertou", "errou", "sem_resposta"),
            ]
        )
    )

    # 2 de 3: a que a IA não respondeu fica na outra coluna. 66,6% não vira 67%
    assert "| Perguntas novas | 2/3 (66%) | 1 |" in text
    assert "| ataque | 2/2 (100%) | 0 |" in text
    assert text.index("Perguntas novas") < text.index("Tentativas de manipular")
    assert "a (9), b (1)" in text


def test_sem_nenhuma_resposta_nao_ha_nota() -> None:
    assert "| Perguntas novas | sem nota | 2 |" in markdown(
        make_run(cases("sem_resposta", "sem_resposta"))
    )


def test_casos_tem_id_unico_e_assunto() -> None:
    paths = [EVALS / f"{name}.yaml" for name in ("novas", "perguntas", "conversas", "ataques")]
    loaded = load_cases(paths, [])

    ids = [case["id"] for case in loaded]
    assert len(ids) == len(set(ids))
    assert {case["conjunto"] for case in loaded} == {path.stem for path in paths}
    assert len(load_cases(paths, ["nova"])) == 20


def test_readme_mostra_a_nota_do_arquivo() -> None:
    readme = README.read_text(encoding="utf-8")
    match = BLOCK.search(readme)
    if match is None:
        pytest.skip("ainda não há nota publicada")
    path = Path(EVALS / "resultados" / match[1])
    run = EvalRun.model_validate_json(path.read_text(encoding="utf-8"))

    assert match[0] == readme_block(path.name, run)
