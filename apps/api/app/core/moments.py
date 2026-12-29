"""Datas por extenso em português, sem depender do locale da máquina."""

from datetime import date, datetime, time

# Na ordem de date.weekday()
WEEKDAYS = (
    "segunda-feira",
    "terça-feira",
    "quarta-feira",
    "quinta-feira",
    "sexta-feira",
    "sábado",
    "domingo",
)


def weekday_name(day: date) -> str:
    return WEEKDAYS[day.weekday()]


def format_moment(moment: datetime) -> str:
    """Como "terça-feira, 29/12, às 18h30"."""
    minutes = f"{moment.minute:02d}" if moment.minute else ""
    return f"{weekday_name(moment)}, {moment:%d/%m}, às {moment.hour}h{minutes}"


def start_of_day(moment: datetime) -> datetime:
    """A meia-noite deste dia, no fuso do próprio horário."""
    return datetime.combine(moment.date(), time.min, tzinfo=moment.tzinfo)
