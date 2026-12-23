from collections.abc import Mapping

import httpx2

from scripts.set_telegram_webhook import ATTEMPTS, register

URL = "https://exemplo.trycloudflare.com/webhooks/telegram"
OK = {"ok": True}
SEM_DNS = {"ok": False, "description": "Bad Request: bad webhook: Failed to resolve host"}
SEM_TOKEN = {"ok": False, "description": "Unauthorized"}


def run(*answers: Mapping[str, object] | None) -> tuple[str | None, int]:
    """Chama register com respostas em sequência; None simula queda de rede."""
    calls = 0

    def handler(request: httpx2.Request) -> httpx2.Response:
        nonlocal calls
        answer = answers[min(calls, len(answers) - 1)]
        calls += 1
        if answer is None:
            raise httpx2.ConnectError("sem rede", request=request)
        return httpx2.Response(200, json=answer)

    with httpx2.Client(transport=httpx2.MockTransport(handler)) as http:
        error = register(http, "123:TOKEN", "segredo", URL, sleep=lambda _: None)
    return error, calls


def test_insiste_ate_o_endereco_ser_publicado() -> None:
    assert run(SEM_DNS, None, SEM_DNS, OK) == (None, 4)


def test_erro_definitivo_nao_e_repetido() -> None:
    assert run(SEM_TOKEN) == ("Unauthorized", 1)


def test_desiste_depois_do_limite_sem_vazar_o_token() -> None:
    error, calls = run(None)

    assert calls == ATTEMPTS
    assert error is not None
    assert "TOKEN" not in error
