"""Registra no Telegram a URL pública do webhook.

Uso (pela raiz do repositório):
    make telegram-webhook URL=https://xxxx.trycloudflare.com

Lê o token e o segredo do .env via Settings, para que eles não apareçam no
histórico do terminal. Nada aqui imprime o token.
"""

import argparse
import sys
import time
from collections.abc import Callable

import httpx2

from app.channels.telegram import API_BASE
from app.core.config import Settings

WEBHOOK_PATH = "/webhooks/telegram"


# Um túnel novo leva alguns minutos para o Telegram conseguir encontrá-lo
ATTEMPTS = 40
WAIT_SECONDS = 10


def register(
    http: httpx2.Client,
    token: str,
    secret: str,
    webhook_url: str,
    sleep: Callable[[float], None] = time.sleep,
) -> str | None:
    """Chama o setWebhook. Devolve o erro, ou None se deu certo.

    Só insiste nas falhas que passam sozinhas: rede e endereço ainda não
    publicado. Token errado, por exemplo, falha na hora.
    """
    error = ""
    for attempt in range(1, ATTEMPTS + 1):
        try:
            data = http.post(
                f"{API_BASE}/bot{token}/setWebhook",
                json={
                    "url": webhook_url,
                    "secret_token": secret,
                    "allowed_updates": ["message"],  # só mensagens: menos ruído
                    "drop_pending_updates": True,  # descarta o que acumulou offline
                },
            ).json()
        except httpx2.HTTPError:
            error = "falha de rede ao chamar o Telegram"
        else:
            if data.get("ok"):
                return None
            error = str(data.get("description"))
            if "resolve host" not in error:
                return error

        if attempt == 1:
            print(f"Ainda não deu certo ({error}).", flush=True)
            print("É normal com um túnel novo. Tentando de novo por alguns minutos...", flush=True)
        if attempt < ATTEMPTS:
            sleep(WAIT_SECONDS)
    return error


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("base_url", help="URL pública da API, ex.: https://xxxx.trycloudflare.com")
    args = parser.parse_args()

    base_url: str = args.base_url.rstrip("/")
    if not base_url.startswith("https://"):
        print("Erro: o Telegram só aceita webhook em HTTPS.", file=sys.stderr)
        return 1

    settings = Settings()
    if settings.telegram_bot_token is None or settings.telegram_webhook_secret is None:
        print(
            "Erro: preencha TELEGRAM_BOT_TOKEN e TELEGRAM_WEBHOOK_SECRET no .env.", file=sys.stderr
        )
        return 1

    webhook_url = base_url + WEBHOOK_PATH
    with httpx2.Client(timeout=15) as http:
        error = register(
            http,
            token=settings.telegram_bot_token.get_secret_value(),
            secret=settings.telegram_webhook_secret.get_secret_value(),
            webhook_url=webhook_url,
        )
    if error:
        print(f"Erro: {error}", file=sys.stderr)
        return 1

    print(f"Webhook registrado: {webhook_url}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
