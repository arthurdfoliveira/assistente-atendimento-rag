import re

import pytest

from app.rag.chunking import find_title, split_text

MAX = 20


def count_words(text: str) -> int:
    return len(text.split())


def split(text: str, max_tokens: int = MAX) -> list[str]:
    return split_text(text, count_words, max_tokens)


def words(count: int, prefix: str = "p") -> str:
    return " ".join(f"{prefix}{number}" for number in range(count))


def test_cada_secao_leva_o_caminho_dos_titulos() -> None:
    text = (
        "# Planos\n\nIntrodução.\n\n## Mensal\n\nCusta 100.\n\n"
        "### Extra\n\nTaxa.\n\n## Anual\n\nCusta 80."
    )

    assert split(text) == [
        "Planos\nIntrodução.",
        "Planos > Mensal\nCusta 100.",
        "Planos > Mensal > Extra\nTaxa.",
        "Planos > Anual\nCusta 80.",
    ]


@pytest.mark.parametrize(
    "text",
    [
        f"# Título\n\n{words(100)}",
        f"# Título\n\n{words(15, 'a')}. {words(15, 'b')}. {words(15, 'c')}.",
        "# Título\n\n" + "\n".join(f"- item {words(6, f'x{n}-')}" for n in range(10)),
        f"# {words(50, 'titulo')}\n\n{words(30)}",
        words(70),
        "",
    ],
    ids=["sem pontuação", "frases", "lista", "título enorme", "sem título", "vazio"],
)
def test_respeita_o_limite_sem_perder_texto(text: str) -> None:
    chunks = split(text)

    assert all(count_words(chunk) <= MAX for chunk in chunks)
    expected = set(re.findall(r"[\w-]+", text)) - {"-"}
    assert expected <= set(re.findall(r"[\w-]+", " ".join(chunks)))


def test_palavra_maior_que_o_limite_nao_trava() -> None:
    chunks = split_text("x" * 100, count_tokens=len, max_tokens=30)

    assert all(len(chunk) <= 30 for chunk in chunks)
    assert "".join(chunks) == "x" * 100


def test_prefere_cortar_no_fim_da_frase() -> None:
    chunks = split(f"{words(14, 'a')}. {words(14, 'b')}.")

    assert chunks == [f"{words(14, 'a')}.", f"{words(14, 'b')}."]


def test_tabela_dividida_repete_o_cabecalho() -> None:
    rows = "\n".join(f"| Plano{n} | {n} |" for n in range(6))
    chunks = split(f"# Preços\n\n| Plano | Valor |\n| --- | --- |\n{rows}")

    assert len(chunks) > 1
    assert all("| Plano | Valor |" in chunk for chunk in chunks)
    assert all(f"| Plano{n} | {n} |" in "\n".join(chunks) for n in range(6))


def test_titulo_sem_conteudo_nem_subtitulo_nao_some() -> None:
    assert split("# Guia\n\n## Aberto todos os dias\n\n## Contato\n\nMande mensagem.") == [
        "Guia > Aberto todos os dias",
        "Guia > Contato\nMande mensagem.",
    ]


def test_find_title() -> None:
    assert find_title("texto\n\n# Planos e preços #\n\n## Outro") == "Planos e preços"
    assert find_title("só texto") is None
