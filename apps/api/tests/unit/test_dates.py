from datetime import date

import pytest

from app.agent.dates import unanswered_day, without_right_days, wrong_days

TODAY = date(2026, 12, 29)  # terça-feira


@pytest.mark.parametrize(
    "text",
    [
        "Amanhã, dia 31 de dezembro, abre às 5h e fecha às 13h.",
        "Amanhã (31/12) abre às 5h.",
        "Amanhã, quinta-feira, abre às 5h.",
        "Amanhã é dia 31.",
        "Amanhã, quarta-feira, 30/11, abre às 5h.",
        "amanha, quinta, dia 30, abre às 5h.",
    ],
)
def test_amanha_com_a_data_errada_e_corrigido(text: str) -> None:
    [correction] = wrong_days(text, TODAY)

    assert correction.endswith(" é quarta-feira, 30/12")


@pytest.mark.parametrize(
    "text",
    [
        "Amanhã, quarta-feira, 30/12, abre às 5h.",
        "Amanhã, dia 30, abre às 5h.",
        "Amanhã (30 de dezembro) abre às 5h.",
        "Hoje, terça, fecha às 23h. Depois de amanhã, dia 31, fecha às 13h.",
        "Amanhã abre às 5h.",
        "Amanhã, 8h às 18h.",
        "Hoje não, mas dia 31 fecha às 13h.",
        "Até amanhã! Dia 31 fechamos às 13h.",
    ],
)
def test_data_certa_ou_de_outro_dia_passa(text: str) -> None:
    assert wrong_days(text, TODAY) == []


def test_virada_do_ano() -> None:
    eve = date(2026, 12, 31)

    assert wrong_days("Amanhã, 1º de janeiro, não abre.", eve) == []
    assert wrong_days("Amanhã, dia 1º, não abre.", eve) == []


def test_so_a_data_conferida_sai_da_conferencia_dos_numeros() -> None:
    text = "Amanhã, dia 30, abre às 5h. O plano custa R$ 30,00."

    assert without_right_days(text, TODAY) == "Amanhã, abre às 5h. O plano custa R$ 30,00."
    assert "31" in without_right_days("Amanhã, dia 31, abre às 5h.", TODAY)


@pytest.mark.parametrize(
    ("question", "answer", "asked"),
    [
        (
            "e depois de amanha?",
            "Em 1º de janeiro não abre.",
            "depois de amanha, quinta-feira, 31/12",
        ),
        ("vai abrir amanhã?", "Abre às 5h e fecha às 13h.", "amanhã, quarta-feira, 30/12"),
        ("vai abrir amanhã?", "Amanhã, quarta-feira, 30/12, abre às 5h.", None),
        ("abre hoje?", "Hoje fecha às 23h.", None),
        ("abre hoje?", "Em 31 de dezembro fecha às 13h.", "hoje, terça-feira, 29/12"),
        ("amanhã passo aí, quanto custa?", "Custa R$ 40,00.", None),
        ("e dia 31?", "Em 31 de dezembro fecha às 13h.", None),
    ],
)
def test_resposta_precisa_ser_do_dia_perguntado(
    question: str, answer: str, asked: str | None
) -> None:
    assert unanswered_day(question, answer, TODAY) == asked
