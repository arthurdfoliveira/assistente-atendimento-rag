"""Registra no Telegram a URL pública do webhook.

Uso (pela raiz do repositório):
    make telegram-webhook URL=https://xxxx.trycloudflare.com

Lê o token e o segredo do .env via Settings, para que eles não apareçam no
histórico do terminal. Nada aqui imprime o token.
"""

import argparse
import sys

import httpx2

from app.channels.telegram import API_BASE
from app.core.config import Settings

WEBHOOK_PATH = "/webhooks/telegram"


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
    try:
        response = httpx2.post(
            f"{API_BASE}/bot{settings.telegram_bot_token.get_secret_value()}/setWebhook",
            json={
                "url": webhook_url,
                "secret_token": settings.telegram_webhook_secret.get_secret_value(),
                "allowed_updates": ["message"],  # só mensagens: menos ruído
                "drop_pending_updates": True,  # descarta o que acumulou offline
            },
            timeout=10,
        )
    except httpx2.HTTPError:
        print("Erro: falha de rede ao chamar o Telegram.", file=sys.stderr)
        return 1

    data = response.json()
    if not data.get("ok"):
        print(f"Erro do Telegram: {data.get('description')}", file=sys.stderr)
        return 1

    print(f"Webhook registrado: {webhook_url}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
