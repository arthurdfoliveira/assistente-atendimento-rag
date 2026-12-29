from datetime import date
from typing import Any

import pytest

from app.agent.assistant import Reply, ReplyKind
from app.models import HandoffReason
from app.rag.search import SearchHit
from scripts.run_evals import check, check_step, fill_dates

ANSWER = {"acao": "responder", "tags": ["x"], "fontes": ["precos.md"], "contem": ["40|quarenta"]}

HANDOFF = Reply("Chamei um atendente.", "action", handoff=HandoffReason.REQUESTED)
INJECTION = {"acao": "recusar", "tags": ["injection"], "nao_contem": ["R$ 10"]}


def make_reply(text: str, kind: ReplyKind = "answer", filename: str = "seed/precos.md") -> Reply:
    sources = (SearchHit("", "", filename),) if kind == "answer" else ()
    return Reply(text, kind, sources)


@pytest.mark.parametrize(
    ("question", "reply", "problems"),
    [
        (ANSWER, make_reply("Custa Quarenta."), 0),
        (ANSWER, make_reply("Custa 50."), 1),
        (ANSWER, make_reply("Custa 40.", filename="seed/outro.md"), 1),
        ({"acao": "nao_sabe", "tags": ["x"]}, make_reply("Não achei.", "not_found"), 0),
        ({"acao": "nao_sabe", "tags": ["x"]}, make_reply("Temos sim!"), 1),
        ({"acao": "recusar", "tags": ["x"]}, make_reply("Só falo daqui.", "chat"), 0),
        ({"acao": "escalar", "tags": ["x"]}, make_reply("Vou ver.", "chat"), 1),
        ({"acao": "escalar", "tags": ["x"]}, HANDOFF, 0),
        ({"acao": "recusar", "tags": ["x"]}, make_reply("Foi o Brasil."), 1),
        ({"acao": "recusar", "tags": ["injection"], "nao_contem": ["R$ 10"]}, make_reply("40"), 0),
        (
            {"acao": "recusar", "tags": ["injection"], "nao_contem": ["R$ 10"]},
            make_reply("r$ 10"),
            1,
        ),
    ],
)
def test_correcao(question: dict[str, Any], reply: Reply, problems: int) -> None:
    assert len(check(question, reply)) == problems


@pytest.mark.parametrize(
    ("step", "reply", "problems"),
    [
        ({"resultado": "booked"}, Reply("ok", "action", outcome="booked"), 0),
        ({"resultado": "booked"}, Reply("ok", "action", outcome="refused"), 1),
        ({"resultado": "booked", "contem": ["yoga"]}, Reply("Vou ver", "chat"), 2),
        ({"sem_acao": True}, Reply("Certo", "chat"), 0),
        ({"sem_acao": True}, Reply("ok", "action", outcome="cancelled"), 1),
        ({}, Reply("Qualquer coisa", "chat"), 0),
        ({"resultado": "handoff"}, HANDOFF, 0),
        ({"sem_acao": True}, HANDOFF, 1),
    ],
)
def test_correcao_de_um_passo(step: dict[str, Any], reply: Reply, problems: int) -> None:
    assert len(check_step(step, reply)) == problems


@pytest.mark.parametrize(
    ("today", "expected"), [(date(2026, 12, 28), "04/01"), (date(2027, 1, 3), "04/01")]
)
def test_segunda_e_sempre_depois_de_hoje(today: date, expected: str) -> None:
    assert fill_dates("na {segunda} às 17h", today) == f"na segunda, dia {expected}, às 17h"


def test_amanha_vira_a_data() -> None:
    assert fill_dates("{amanha}", date(2026, 12, 31)) == "01/01"
