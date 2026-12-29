"""Divide um documento em trechos que cabem no modelo de embedding.

O modelo lê até um certo número de tokens e ignora o resto sem avisar. Um trecho
grande demais teria um pedaço invisível para a busca, então o limite é medido com
o tokenizador do próprio modelo.

Cada trecho começa com o caminho dos títulos ("Planos > Plano mensal"). Sozinha, a
frase "Custa R$ 99,90" não diz do que está falando.
"""

import re
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field

# Muda quando a divisão ou o cálculo dos embeddings muda, para os documentos serem
# processados de novo
CHUNKER_VERSION = 2

HEADING = re.compile(r"^(#{1,6})\s+(.+?)\s*#*$")
LIST_ITEM = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+")
TABLE_RULE = re.compile(r"^\s*\|?[\s:|-]*-[\s:|-]*\|?\s*$")
SENTENCE_END = re.compile(r"(?<=[.!?;:])\s+")

CountTokens = Callable[[str], int]


@dataclass
class Unit:
    """Menor pedaço que tentamos não partir: parágrafo, item ou linha de tabela."""

    text: str
    # Cabeçalho da tabela, repetido em cada trecho: sem ele a linha perde o sentido
    table_header: str | None = None


@dataclass
class Section:
    path: list[str]
    lines: list[str] = field(default_factory=list)

    @property
    def is_blank(self) -> bool:
        return not any(line.strip() for line in self.lines)


def split_text(text: str, count_tokens: CountTokens, max_tokens: int) -> list[str]:
    chunks: list[str] = []
    for section in _sections(text):
        chunks.extend(_split_section(section, count_tokens, max_tokens))
    return chunks


def find_title(text: str) -> str | None:
    """O primeiro título do documento, se houver."""
    for line in text.splitlines():
        if match := HEADING.match(line):
            return match[2]
    return None


def _sections(text: str) -> Iterator[Section]:
    sections = [Section(path=[])]
    levels: list[int] = []
    for line in text.splitlines():
        match = HEADING.match(line)
        if match is None:
            sections[-1].lines.append(line)
            continue
        level = len(match[1])
        path = list(sections[-1].path)
        while levels and levels[-1] >= level:
            levels.pop()
            path.pop()
        levels.append(level)
        sections.append(Section(path=[*path, match[2]]))

    for index, section in enumerate(sections):
        if not section.is_blank:
            yield section
            continue
        following = sections[index + 1] if index + 1 < len(sections) else None
        is_parent = following is not None and following.path[: len(section.path)] == section.path
        # Um título só com subtítulos já aparece no caminho deles
        if section.path and not is_parent:
            yield section


def _units(lines: list[str]) -> Iterator[Unit]:
    paragraph: list[str] = []
    index = 0
    while index < len(lines):
        line = lines[index]
        is_table = (
            "|" in line
            and index + 1 < len(lines)
            and TABLE_RULE.match(lines[index + 1]) is not None
        )
        if paragraph and (is_table or not line.strip() or LIST_ITEM.match(line)):
            yield Unit("\n".join(paragraph))
            paragraph = []
        if is_table:
            header = f"{line.strip()}\n{lines[index + 1].strip()}"
            index += 2
            while index < len(lines) and "|" in lines[index]:
                yield Unit(lines[index].strip(), table_header=header)
                index += 1
            continue
        if line.strip():
            paragraph.append(line.strip())
        index += 1
    if paragraph:
        yield Unit("\n".join(paragraph))


def _split_section(section: Section, count_tokens: CountTokens, max_tokens: int) -> Iterator[str]:
    units = list(_units(section.lines))
    prefix = " > ".join(section.path)
    if prefix and count_tokens(prefix) > max_tokens // 2:
        # Título enorme: vira texto comum, para sobrar espaço para o conteúdo
        units.insert(0, Unit(prefix))
        prefix = ""

    def render(current: list[Unit]) -> str:
        parts = [prefix] if prefix else []
        header: str | None = None
        for unit in current:
            if unit.table_header and unit.table_header != header:
                parts.append(unit.table_header)
            header = unit.table_header
            parts.append(unit.text)
        return "\n".join(parts)

    def fits(current: list[Unit]) -> bool:
        return count_tokens(render(current)) <= max_tokens

    current: list[Unit] = []
    pending = units[::-1]
    while pending:
        unit = pending.pop()
        if fits([*current, unit]):
            current.append(unit)
        elif current:
            yield render(current)
            current = []
            pending.append(unit)
        else:
            # Não cabe nem sozinho: parte ao meio e tenta de novo
            pending.extend(reversed(_halve(unit)))
    if current or not units:
        yield render(current)


def _halve(unit: Unit) -> list[Unit]:
    """Parte no fim de frase mais central; sem frase, entre palavras; por último, no meio."""
    text = unit.text
    middle = len(text) // 2
    cuts = [match.end() for match in SENTENCE_END.finditer(text)]
    cuts = cuts or [match.end() for match in re.finditer(r"\s+", text)]
    cuts = [cut for cut in cuts if 0 < cut < len(text)] or [middle]
    cut = min(cuts, key=lambda position: abs(position - middle))
    if cut == 0:
        # O cabeçalho da tabela sozinho já estoura o limite: a linha segue sem ele
        return [Unit(unit.text)]
    return [
        Unit(text[:cut].strip(), unit.table_header),
        Unit(text[cut:].strip(), unit.table_header),
    ]
