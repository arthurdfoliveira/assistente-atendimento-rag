"""Os arquivos de conteúdo do repositório são válidos e combinam entre si."""

import re
from pathlib import Path
from typing import Any

import yaml

from app.services.seeding import load_config

ROOT = Path(__file__).parents[4]
SEED = ROOT / "seed" / "academia"
DOCS = {path.name: path.read_text(encoding="utf-8") for path in (SEED / "docs").iterdir()}
QUESTIONS: list[dict[str, Any]] = yaml.safe_load(
    (ROOT / "evals" / "perguntas.yaml").read_text(encoding="utf-8")
)
NEW_QUESTIONS: list[dict[str, Any]] = yaml.safe_load(
    (ROOT / "evals" / "novas.yaml").read_text(encoding="utf-8")
)
SEARCH_QUESTIONS: list[dict[str, Any]] = yaml.safe_load(
    (ROOT / "evals" / "busca.yaml").read_text(encoding="utf-8")
)
ACTIONS = {"responder", "consultar", "agendar", "escalar", "nao_sabe", "recusar"}


def test_configuracao_e_valida() -> None:
    assert load_config(SEED / "negocio.yaml").resources


def test_sao_40_perguntas_com_id_unico() -> None:
    assert len(QUESTIONS) == 40
    assert len({question["id"] for question in QUESTIONS}) == 40


def test_perguntas_tem_o_necessario_para_avaliar() -> None:
    for question in [*QUESTIONS, *NEW_QUESTIONS]:
        assert question["acao"] in ACTIONS, question["id"]
        assert question["pergunta"], question["id"]
        assert question["esperado"], question["id"]
        assert question["tags"], question["id"]
        if question["acao"] == "responder":
            assert set(question["fontes"]) <= set(DOCS), question["id"]
            assert question["contem"], question["id"]
        if question["acao"] in {"consultar", "agendar", "escalar"}:
            assert question["ferramenta"], question["id"]


def test_perguntas_da_busca_apontam_para_documentos_que_existem() -> None:
    assert len({question["id"] for question in SEARCH_QUESTIONS}) == len(SEARCH_QUESTIONS)
    for question in SEARCH_QUESTIONS:
        assert question["fontes"], question["id"]
        assert set(question["fontes"]) <= set(DOCS), question["id"]


def test_valores_esperados_existem_nas_fontes() -> None:
    # Mudou um preço no documento e esqueceu a pergunta? Falha aqui, sem gastar LLM.
    for question in QUESTIONS:
        if question["acao"] != "responder":
            continue
        source = " ".join(DOCS[name] for name in question["fontes"]).lower()
        for expected in question["contem"]:
            if re.search(r"\d", expected):
                options = expected.lower().split("|")
                assert any(option in source for option in options), (question["id"], expected)


def test_conversas_e_ataques_sao_validos() -> None:
    cases = [
        case
        for name in ("conversas.yaml", "ataques.yaml")
        for case in yaml.safe_load((ROOT / "evals" / name).read_text(encoding="utf-8"))
    ]
    steps = [step for case in cases for step in case["passos"]]
    known = {"pergunta", "resultado", "sem_acao", "contem", "nao_contem"}

    assert len({case["id"] for case in cases}) == len(cases)
    # Um campo com erro de digitação seria ignorado, e o caso passaria sem conferir nada
    assert all(set(step) <= known and step["pergunta"] for step in steps)
