from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from app.models import HandoffReason
from app.schemas.business import BusinessConfig
from app.services.handoff import handoff_message, is_call_command, is_return_command, next_opening

ZONE = ZoneInfo("America/Sao_Paulo")
BUSINESS = BusinessConfig.model_validate(
    {
        "name": "Barbearia",
        "description": "uma barbearia",
        "tone": "Direto",
        "timezone": "America/Sao_Paulo",
        "human_support_hours": [
            {"days": ["seg", "ter", "qua", "qui", "sex"], "opens": "08:00", "closes": "20:00"},
            {"days": ["sab"], "opens": "08:00", "closes": "12:30"},
        ],
        "closed_dates": ["2027-01-11"],
        "support_notice": "Isto é um teste.",
    }
)


def at(day: int, hour: int, minute: int = 0) -> datetime:
    return datetime(2027, 1, day, hour, minute, tzinfo=ZONE)  # 4/1 é segunda-feira


@pytest.mark.parametrize(
    ("now", "opening"),
    [
        (at(4, 8), at(4, 8)),
        (at(4, 19, 59), at(4, 19, 59)),
        (at(4, 7), at(4, 8)),  # antes de abrir
        (at(4, 20), at(5, 8)),  # na hora em que fecha
        (at(8, 21), at(9, 8)),  # sexta à noite: sábado
        (at(9, 13), at(12, 8)),  # sábado à tarde: domingo não abre e segunda é feriado
    ],
)
def test_proximo_horario_de_atendimento(now: datetime, opening: datetime) -> None:
    assert next_opening(BUSINESS, now) == opening


def test_mensagem_dentro_do_horario() -> None:
    message = handoff_message(BUSINESS, at(4, 10), HandoffReason.REQUESTED)

    assert message == (
        "Chamei um atendente. Ele responde por aqui mesmo.\n\nIsto é um teste.\n\n"
        'Para voltar a falar comigo, escreva "voltar".'
    )


def test_mensagem_fora_do_horario_diz_quando_volta() -> None:
    message = handoff_message(BUSINESS, at(9, 13), HandoffReason.UPSET)

    assert message.startswith(
        "Sinto muito pelo transtorno. Nossa equipe atende de segunda a sexta, das 8h às 20h, e"
        " sábado, das 8h às 12h30. Seu pedido ficou registrado, e a resposta vem a partir de"
        " terça-feira, 12/01, às 8h."
    )


def test_horario_e_convertido_para_o_fuso_do_negocio() -> None:
    utc = datetime(2027, 1, 4, 22, 30, tzinfo=ZoneInfo("UTC"))  # 19h30 em São Paulo

    assert "Chamei um atendente" in handoff_message(BUSINESS, utc, HandoffReason.REQUESTED)


def test_comandos_valem_so_para_a_mensagem_inteira() -> None:
    assert is_call_command(" Atendente! ")
    assert is_call_command("quero falar com um humano")
    assert not is_call_command("o atendente me disse que era grátis")
    assert is_return_command("Voltar.")
    assert not is_return_command("quero voltar a treinar")
