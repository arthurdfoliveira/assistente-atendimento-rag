import pytest

from app.services.rate_limit import client_address, network_code, waiting_time


@pytest.mark.parametrize(
    ("forwarded_for", "proxies", "expected"),
    [
        # Sem intermediário nosso, o cabeçalho é só o que o visitante escreveu
        ("1.1.1.1", 0, "10.0.0.9"),
        ("2.2.2.2", 1, "2.2.2.2"),
        # O visitante inventou o começo da lista: vale o que o nosso servidor acrescentou
        ("1.1.1.1, 2.2.2.2", 1, "2.2.2.2"),
        ("1.1.1.1, 2.2.2.2, 3.3.3.3", 2, "2.2.2.2"),
        (None, 1, "10.0.0.9"),
        ("2.2.2.2", 2, "10.0.0.9"),
    ],
)
def test_ip_nao_pode_ser_inventado(forwarded_for: str | None, proxies: int, expected: str) -> None:
    assert client_address("10.0.0.9", forwarded_for, proxies) == expected


def test_codigo_do_ip_nao_mostra_o_ip_e_depende_do_segredo() -> None:
    code = network_code("203.0.113.7", b"a")

    assert "203" not in code
    assert code == network_code("203.0.113.7", b"a")
    assert code != network_code("203.0.113.8", b"a")
    assert code != network_code("203.0.113.7", b"b")


def test_ipv6_da_mesma_casa_conta_junto() -> None:
    first, second = (network_code(f"2001:db8:1:2::{end}", b"a") for end in ("1", "ffff"))

    assert first == second
    assert first != network_code("2001:db8:1:3::1", b"a")


@pytest.mark.parametrize(
    ("seconds", "text"),
    [(1, "1 segundo"), (59, "59 segundos"), (61, "2 min"), (3600, "1 h"), (80000, "23 h")],
)
def test_tempo_de_espera(seconds: int, text: str) -> None:
    assert waiting_time(seconds) == text
