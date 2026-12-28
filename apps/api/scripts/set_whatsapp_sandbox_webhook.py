"""Registra o webhook no ambiente de testes do WhatsApp da 360dialog.

Uso (pela raiz do repositório):
    make whatsapp-sandbox URL=https://xxxx.trycloudflare.com

Lê a chave do .env e não a imprime, nem o endereço completo, que leva um código secreto.
Não envia mensagem, então não gasta nenhum dos 25 envios.
"""

import argparse
import sys

import httpx2
from pydantic import SecretStr

from app.channels.whatsapp import SANDBOX_BASE, SANDBOX_REFUSALS, sandbox_path_secret
from app.core.config import Settings


def register(http: httpx2.Client, api_key: SecretStr, base_url: str) -> str | None:
    """Devolve o erro, ou None se deu certo."""
    url = f"{base_url}/webhooks/whatsapp/sandbox/{sandbox_path_secret(api_key)}"
    try:
        response = http.post(
            f"{SANDBOX_BASE}/configs/webhook",
            headers={"D360-API-KEY": api_key.get_secret_value()},
            json={"url": url},
        )
    except httpx2.HTTPError:
        return "falha de rede ao chamar a 360dialog"
    if response.is_error:
        reason = SANDBOX_REFUSALS[401] if response.status_code == 401 else "tente de novo"
        return f"a 360dialog respondeu {response.status_code} ({reason})"
    return None


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("base_url", help="URL pública da API, ex.: https://xxxx.trycloudflare.com")
    base_url: str = parser.parse_args().base_url.rstrip("/")
    if not base_url.startswith("https://"):
        print("Erro: a 360dialog só aceita webhook em HTTPS.", file=sys.stderr)
        return 1

    api_key = Settings().whatsapp_sandbox_key
    if api_key is None:
        print("Erro: preencha WHATSAPP_SANDBOX_KEY no .env.", file=sys.stderr)
        return 1

    with httpx2.Client(timeout=15) as http:
        error = register(http, api_key, base_url)
    if error:
        print(f"Erro: {error}", file=sys.stderr)
        return 1

    print(f"Webhook do WhatsApp de testes registrado: {base_url}")
    print("Se o túnel for novo, espere uns minutos antes de mandar a primeira mensagem.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
