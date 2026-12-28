"""O que o cliente lê ao ser passado para um atendente, e os comandos que ele pode usar.

Tudo aqui é código, sem LLM: quem pede uma pessoa não pode depender da IA estar no ar,
nem receber dela uma promessa de horário errada.
"""

from collections.abc import Sequence
from datetime import datetime, time, timedelta

from app.core.moments import WEEKDAYS, format_moment
from app.core.text import normalize
from app.models import HandoffReason
from app.schemas.business import BusinessConfig, OpeningHours, Weekday

# Só a mensagem inteira conta: "o atendente me disse que..." não é um pedido
CALL_COMMANDS = {
    "atendente",
    "humano",
    "um atendente",
    "um humano",
    "falar com atendente",
    "falar com um atendente",
    "quero um atendente",
    "quero falar com um atendente",
    "quero falar com um humano",
}
RETURN_COMMANDS = {"voltar", "voltar ao bot", "voltar para o bot"}

BOT_OFF = 'O assistente está indisponível agora. Escreva "atendente" para falar com a nossa equipe.'
WELCOME_BACK = "Voltei! Como posso ajudar?"
RETURN_TIP = 'Para voltar a falar comigo, escreva "voltar".'
SEARCH_DAYS = 30


def is_call_command(text: str) -> bool:
    return normalize(text) in CALL_COMMANDS


def is_return_command(text: str) -> bool:
    return normalize(text) in RETURN_COMMANDS


def handoff_message(
    business: BusinessConfig, now: datetime, reason: HandoffReason, *, bot_enabled: bool = True
) -> str:
    now = now.astimezone(business.zone)
    opening = next_opening(business, now)
    if opening == now:
        status = "Chamei um atendente. Ele responde por aqui mesmo."
    else:
        status = f"Nossa equipe atende {describe_hours(business.human_support_hours)}."
        status += " Seu pedido ficou registrado"
        status += f", e a resposta vem a partir de {format_moment(opening)}." if opening else "."
    sorry = "Sinto muito pelo transtorno. " if reason is HandoffReason.UPSET else ""
    # Com o bot desligado não há para quem voltar
    parts = [sorry + status, business.support_notice, RETURN_TIP if bot_enabled else ""]
    return "\n\n".join(part for part in parts if part)


def next_opening(business: BusinessConfig, now: datetime) -> datetime | None:
    """Quando há alguém para atender. Se for agora, devolve o próprio `now`."""
    for offset in range(SEARCH_DAYS):
        day = now.date() + timedelta(days=offset)
        if day in business.closed_dates:
            continue
        weekday = list(Weekday)[day.weekday()]
        for hours in sorted(business.human_support_hours, key=lambda item: item.opens):
            if weekday not in hours.days:
                continue
            opens = datetime.combine(day, hours.opens, tzinfo=now.tzinfo)
            closes = datetime.combine(day, hours.closes, tzinfo=now.tzinfo)
            if opens <= now < closes:
                return now
            if now < opens:
                return opens
    return None


def describe_hours(hours: Sequence[OpeningHours]) -> str:
    """Como "de segunda a sexta, das 8h às 20h, e sábado, das 8h às 13h"."""
    parts = [
        f"{_describe_days(item.days)}, das {_clock(item.opens)} às {_clock(item.closes)}"
        for item in hours
    ]
    return ", e ".join(parts)


def _describe_days(days: Sequence[Weekday]) -> str:
    order = list(Weekday)
    indexes = sorted(order.index(day) for day in days)
    names = [WEEKDAYS[index].removesuffix("-feira") for index in indexes]
    is_run = indexes == list(range(indexes[0], indexes[0] + len(indexes)))
    if is_run and len(names) > 2:
        return f"de {names[0]} a {names[-1]}"
    return " e ".join([", ".join(names[:-1]), names[-1]]) if len(names) > 1 else names[0]


def _clock(value: time) -> str:
    return f"{value.hour}h{value.minute:02d}" if value.minute else f"{value.hour}h"
