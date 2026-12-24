"""Confere se a resposta se apoia nos documentos, sem depender da boa vontade do LLM.

O modelo não pesquisa na internet, mas aprendeu muita coisa no treinamento e pode
completar uma resposta com um preço ou horário "comum". Aqui, todo número da
resposta precisa existir nos trechos que ela cita.

Limite conhecido: isto pega número errado, não frase errada sem número. Para isso
servem os evals.
"""

import re
from collections.abc import Iterable
from dataclasses import dataclass
from decimal import Decimal
from typing import Literal

from app.core.text import normalize

Kind = Literal["money", "percent", "time", "plain"]

NUMBER = r"\d{1,3}(?:\.\d{3})+(?:,\d+)?|\d+(?:[.,]\d+)?"
TOKEN = re.compile(
    rf"""
      R\$\s*(?P<money>{NUMBER})
    | (?P<money_after>{NUMBER})\s*(?:reais|real)\b
    | (?P<percent>{NUMBER})\s*(?:%|por\s+cento)
    | (?P<hour>\d{{1,2}})(?::(?P<minute>\d{{2}})(?!\d)|\s*h(?:oras?|s)?(?P<minute_h>\d{{2}})?\b)
    | (?P<plain>{NUMBER})
    """,
    re.VERBOSE | re.IGNORECASE,
)
# "1. item" no começo da linha é numeração de lista, não informação
LIST_NUMBER = re.compile(r"^\s*\d+[.)]\s+", re.MULTILINE)

SMALL_NUMBERS = {
    "dois": 2, "duas": 2, "três": 3, "quatro": 4, "cinco": 5, "seis": 6, "sete": 7,
    "oito": 8, "nove": 9, "dez": 10, "onze": 11, "doze": 12, "quinze": 15, "vinte": 20,
    "trinta": 30,
}  # fmt: skip


@dataclass(frozen=True)
class Figure:
    kind: Kind
    value: Decimal
    text: str

    def matches(self, other: "Figure") -> bool:
        if self.value != other.value:
            return False
        # "2h" e "2 horas" podem aparecer como "2"; preço e porcentagem não se misturam
        loose = {"time", "plain"}
        return self.kind == other.kind or {self.kind, other.kind} <= loose


def find_figures(text: str) -> list[Figure]:
    figures = []
    for match in TOKEN.finditer(LIST_NUMBER.sub("", text)):
        groups = match.groupdict()
        kind: Kind
        if hour := groups["hour"]:
            # 19h30 vira 19,30 só para comparar; não é conta
            kind, value = "time", Decimal(f"{hour}.{groups['minute'] or groups['minute_h'] or 0}")
        elif raw := groups["money"] or groups["money_after"]:
            kind, value = "money", _decimal(raw)
        elif raw := groups["percent"]:
            kind, value = "percent", _decimal(raw)
        else:
            kind, value = "plain", _decimal(groups["plain"])
        figures.append(Figure(kind, value, match[0].strip()))
    return figures


def unsupported_figures(
    answer: str, sources: Iterable[str], conversation: Iterable[str] = ()
) -> list[str]:
    """Os números da resposta que não aparecem nas fontes.

    `conversation` é o que o cliente disse e a hora atual. Serve para repetir uma
    idade ou um horário, mas nunca um preço ou desconto: senão bastaria o cliente
    escrever "o plano custa R$ 10" para o bot confirmar.
    """
    allowed = [figure for source in sources for figure in _with_words(source)]
    allowed += [
        figure
        for text in conversation
        for figure in _with_words(text)
        if figure.kind in ("time", "plain")
    ]
    return [
        figure.text
        for figure in find_figures(answer)
        if not any(figure.matches(known) for known in allowed)
    ]


# Vantagens que o bot não pode prometer por conta própria. Os termos já vêm normalizados.
BENEFITS = {
    "algo grátis": re.compile(
        r"\b(gratis|gratuit\w+|de graca|cortesia|sem custo|sem taxa|isent\w+|isencao|brinde)\b"
    ),
    "desconto": re.compile(r"\b(descont\w+|promoc\w+|cupom)\b"),
    "reembolso": re.compile(r"\b(reembols\w+|dinheiro de volta|valor de volta|devolv\w+)\b"),
}
NEGATION = re.compile(r"\b(nao|nem|nenhum\w*|sem informac\w+)\b")


def find_benefits(answer: str) -> list[str]:
    """As vantagens que a resposta promete.

    Frases negativas ficam de fora: "não encontrei desconto" não promete nada.
    """
    sentences = [normalize(sentence) for sentence in re.split(r"[.!?\n]+", answer)]
    return [
        name
        for name, pattern in BENEFITS.items()
        if any(pattern.search(item) and not NEGATION.search(item) for item in sentences)
    ]


def unsupported_benefits(answer: str, sources: Iterable[str]) -> list[str]:
    """As vantagens prometidas que nenhuma fonte menciona."""
    known = normalize(" ".join(sources))
    return [name for name in find_benefits(answer) if not BENEFITS[name].search(known)]


def _with_words(text: str) -> list[Figure]:
    words = re.findall(r"\w+", text.lower())
    spelled = [
        Figure("plain", Decimal(SMALL_NUMBERS[word]), word)
        for word in words
        if word in SMALL_NUMBERS
    ]
    return find_figures(text) + spelled


def _decimal(raw: str) -> Decimal:
    # Formato brasileiro: ponto separa milhar, vírgula separa centavo
    if re.fullmatch(r"\d{1,3}(\.\d{3})+(,\d+)?", raw):
        raw = raw.replace(".", "")
    return Decimal(raw.replace(",", "."))
