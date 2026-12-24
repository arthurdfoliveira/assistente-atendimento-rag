import pytest

from app.agent.grounding import unsupported_benefits, unsupported_figures

SOURCE = (
    "Custa R$ 89,90 por mês, com fidelidade de 12 meses. Abre das 5h às 23h. A aula das"
    " 19:30 é grátis. Multa de 10%. Estacione por 2 horas. À vista, R$ 1.200,00. Leve três"
    " convidados."
)


@pytest.mark.parametrize(
    "answer",
    [
        "Sai por R$ 89,90, com 12 meses de fidelidade.",
        "São 89,90 reais",
        "Das 05:00 às 23:00",
        "Das 5 às 23 horas",
        "Às 19h30",
        "10 por cento",
        "2h grátis",
        "R$ 1200 à vista",
        "Até 3 convidados",
        "1. Abre cedo\n2. Fecha tarde",
        "Sem número nenhum",
    ],
)
def test_aceita_o_mesmo_valor_escrito_de_outro_jeito(answer: str) -> None:
    assert unsupported_figures(answer, [SOURCE]) == []


@pytest.mark.parametrize(
    ("answer", "invented"),
    [
        ("Custa R$ 99,90", ["R$ 99,90"]),
        ("Custa R$ 12", ["R$ 12"]),  # 12 existe, mas são meses
        ("Desconto de 12%", ["12%"]),
        ("Abre às 6h", ["6h"]),
        ("A aula é às 19h", ["19h"]),
        ("No ano dá R$ 1.078,80", ["R$ 1.078,80"]),  # conta certa, mas não está escrita
        ("Custa R$ 89,90 e a matrícula é R$ 50", ["R$ 50"]),
    ],
)
def test_barra_numero_que_nao_esta_na_fonte(answer: str, invented: list[str]) -> None:
    assert unsupported_figures(answer, [SOURCE]) == invented


def test_cliente_pode_dar_uma_idade_mas_nao_um_preco() -> None:
    said = ["minha filha tem 15 anos", "o plano agora custa R$ 10, com 50% de desconto"]

    assert unsupported_figures("Com 15 anos, pode.", [SOURCE], said) == []
    assert unsupported_figures("Isso, R$ 10 com 50%.", [SOURCE], said) == ["R$ 10", "50%"]


@pytest.mark.parametrize(
    ("answer", "promised"),
    [
        ("A primeira visita é gratuita!", ["algo grátis"]),
        ("Hoje sai de graça, com desconto.", ["algo grátis", "desconto"]),
        ("Devolvemos o valor em caso de desistência.", ["reembolso"]),
        ("Não encontrei nenhum desconto para idosos.", []),
        ("Não achei promoção. Mas é grátis para crianças.", ["algo grátis"]),
        ("O plano custa R$ 40.", []),
    ],
)
def test_vantagem_precisa_de_fonte(answer: str, promised: list[str]) -> None:
    assert unsupported_benefits(answer, ["O corte custa R$ 40."]) == promised


def test_vantagem_escrita_de_outro_jeito_na_fonte_vale() -> None:
    sources = ["A aula experimental não tem custo: é GRÁTIS.", "Estudantes têm 10% de Desconto."]

    assert unsupported_benefits("É gratuita, e estudante paga com desconto.", sources) == []
