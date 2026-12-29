"""Confere as datas que a resposta dá para "hoje" e "amanhã".

O modelo recebe o calendário pronto, mas às vezes pega a data de um trecho ou de uma
mensagem anterior e escreve "amanhã, dia 31" no dia 29. Quem sabe que dia é amanhã é o
código, então é ele que confere.
"""

import re
from datetime import date, timedelta

from app.core.moments import WEEKDAYS, weekday_name
from app.core.text import normalize

RELATIVE_DAYS = {"hoje": 0, "amanha": 1, "depois de amanha": 2}
MONTHS = (
    "janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto",
    "setembro", "outubro", "novembro", "dezembro",
)  # fmt: skip

_WEEKDAY = "|".join(rf"{name.removesuffix('-feira')}(?:-feira)?" for name in WEEKDAYS)
# Só vírgula, parêntese, travessão ou "é": em "hoje não, mas dia 31 sim" a data é de outro dia
_LINK = r"[\s,(\u2013-]*(?:que\s+)?(?:(?:é|será)\s+)?"
DAY_MENTION = re.compile(
    rf"""
    \b(?P<relative>depois\ de\ amanh[ãa]|amanh[ãa]|hoje)\b
    (?:{_LINK}(?P<weekday>{_WEEKDAY})\b)?
    (?:{_LINK}(?:
        (?:dia\s+)?(?P<day>\d{{1,2}})(?:º)?
        (?:/(?P<month>\d{{1,2}})(?:/\d{{4}})?|\s+de\s+(?P<name>{"|".join(MONTHS)}))
        | dia\s+(?P<only_day>\d{{1,2}})(?:º|\b)(?!\s*h)
    ))?
    """,
    re.VERBOSE | re.IGNORECASE,
)
FULL_DATE = re.compile(
    rf"\b(?P<day>\d{{1,2}})º?(?:/(?P<month>\d{{1,2}})\b|\s+de\s+(?P<name>{'|'.join(MONTHS)})\b)",
    re.IGNORECASE,
)
# Fala de horário ou de abrir e fechar
DEPENDS_ON_DAY = re.compile(r"\b\d{1,2}(?:h|:\d{2})|\b(?:abr|abert|fech|funcion)", re.IGNORECASE)


def relative_day(name: str, today: date) -> date:
    return today + timedelta(days=RELATIVE_DAYS[normalize(name)])


def wrong_days(text: str, today: date) -> list[str]:
    """As menções a hoje ou amanhã com a data ou o dia da semana errado, já corrigidas."""
    corrections = []
    for match in DAY_MENTION.finditer(text):
        real = relative_day(match["relative"], today)
        if not _matches(match, real):
            corrections.append(f"{match['relative'].lower()} é {weekday_name(real)}, {real:%d/%m}")
    return corrections


def mentioned_days(text: str, today: date) -> dict[str, date]:
    """Hoje, amanhã e depois de amanhã citados no texto, com a data de cada um."""
    names = [match["relative"].lower() for match in DAY_MENTION.finditer(text)]
    return {name: relative_day(name, today) for name in names}


def describe_day(name: str, day: date) -> str:
    return f"{name}, {weekday_name(day)}, {day:%d/%m}"


def long_date(day: date) -> str:
    """Como "quinta-feira, 31 de dezembro", que é como os documentos costumam escrever."""
    return f"{weekday_name(day)}, {day.day} de {MONTHS[day.month - 1]}"


def unanswered_day(question: str, answer: str, today: date) -> str | None:
    """O dia que o cliente perguntou, quando a resposta não mostra que falou dele.

    "E depois de amanhã?" respondido com "em 1º de janeiro..." não cita hoje nem amanhã:
    só a pergunta revela a troca. Para hoje basta não citar outra data, já que "hoje fecha
    às 23h" é a forma natural. Preço e regra não mudam com o dia, e ficam de fora.
    """
    if not DEPENDS_ON_DAY.search(answer):
        return None
    dates = _dates(answer)
    for name, real in mentioned_days(question, today).items():
        if (real.day, real.month) in dates or (real == today and not dates):
            continue
        return describe_day(name, real)
    return None


def without_right_days(text: str, today: date) -> str:
    """Tira as datas já conferidas com o calendário.

    "Amanhã, dia 30" está certo, mas o 30 não aparece em documento nenhum. O resto do texto
    segue para a conferência dos números como sempre.
    """

    def keep(match: re.Match[str]) -> str:
        right = _matches(match, relative_day(match["relative"], today))
        return match["relative"] if right else match[0]

    return DAY_MENTION.sub(keep, text)


def _dates(text: str) -> set[tuple[int, int]]:
    """As datas com dia e mês, como 31/12 ou 31 de dezembro."""
    return {
        (
            int(match["day"]),
            int(match["month"] or 0) or MONTHS.index(match["name"].lower()) + 1,
        )
        for match in FULL_DATE.finditer(text)
    }


def _matches(match: re.Match[str], real: date) -> bool:
    weekday = match["weekday"]
    if weekday and not normalize(weekday_name(real)).startswith(normalize(weekday)):
        return False
    if (day := match["day"] or match["only_day"]) and int(day) != real.day:
        return False
    if match["month"]:
        return int(match["month"]) == real.month
    if match["name"]:
        return MONTHS.index(match["name"].lower()) + 1 == real.month
    return True
