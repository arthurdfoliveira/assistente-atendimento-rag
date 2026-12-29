"""Limite de mensagens, para ninguém gastar sozinho a cota gratuita do dia."""

import hashlib
import hmac
import ipaddress
from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import Any

from redis.asyncio import Redis

from app.core.config import Settings

MINUTE = 60
DAY = 24 * 60 * 60

# Roda inteiro dentro do Redis, sem nada no meio: duas mensagens ao mesmo tempo não
# passam juntas pela última vaga. Só conta se todos os limites deixarem, para uma
# mensagem recusada não gastar o total do dia, que é de todos.
SPEND = """
if redis.call('EXISTS', KEYS[1]) == 1 then return {0, 0} end
for i = 2, #KEYS do
  if tonumber(redis.call('GET', KEYS[i]) or '0') >= tonumber(ARGV[(i - 1) * 2 - 1]) then
    return {i - 1, redis.call('TTL', KEYS[i])}
  end
end
for i = 2, #KEYS do
  if redis.call('INCR', KEYS[i]) == 1 then
    redis.call('EXPIRE', KEYS[i], ARGV[(i - 1) * 2])
  end
end
redis.call('SET', KEYS[1], 1, 'EX', ARGV[#ARGV])
return {0, 0}
"""


class Scope(StrEnum):
    BURST = "burst"
    DAY = "day"
    # O total de todos os visitantes: quem recebe este aviso não fez nada demais
    TOTAL = "total"


@dataclass(frozen=True)
class Window:
    key: str
    limit: int
    seconds: int
    scope: Scope


class RateLimitedError(Exception):
    def __init__(self, scope: Scope, retry_after: int) -> None:
        super().__init__(scope, retry_after)
        self.scope = scope
        self.retry_after = retry_after


class RateLimiter:
    """Conta as mensagens no Redis. Cada janela começa na primeira mensagem dela."""

    def __init__(self, redis: Redis, settings: Settings) -> None:
        self._redis = redis
        self._settings = settings

    async def spend(self, message_key: str, visitor: str, network: str | None = None) -> None:
        """Conta uma mensagem ou levanta RateLimitedError. Repetir a mesma não conta de novo.

        `network` é o código do IP, que só o chat do site conhece.
        """
        windows = self._windows(visitor, network)
        prefix = f"limit:{self._settings.tenant_slug}"
        keys = [f"{prefix}:seen:{message_key}", *(f"{prefix}:{item.key}" for item in windows)]
        numbers = [number for item in windows for number in (str(item.limit), str(item.seconds))]
        # A biblioteca não sabe dizer se a resposta é síncrona ou não
        evaluation: Any = self._redis.eval(SPEND, len(keys), *keys, *numbers, str(DAY))
        blocked, retry_after = await evaluation
        if blocked:
            raise RateLimitedError(windows[blocked - 1].scope, max(retry_after, 1))

    def _windows(self, visitor: str, network: str | None) -> Sequence[Window]:
        limits = self._settings
        windows = [
            Window(f"visitor:{visitor}:m", limits.limit_visitor_minute, MINUTE, Scope.BURST),
            Window(f"visitor:{visitor}:d", limits.limit_visitor_day, DAY, Scope.DAY),
        ]
        if network:
            windows += [
                Window(f"ip:{network}:m", limits.limit_ip_minute, MINUTE, Scope.BURST),
                Window(f"ip:{network}:d", limits.limit_ip_day, DAY, Scope.DAY),
            ]
        return [*windows, Window("total:d", limits.limit_total_day, DAY, Scope.TOTAL)]


def client_address(peer: str, forwarded_for: str | None, trusted_proxies: int) -> str:
    """O IP de quem mandou a mensagem.

    Cada servidor intermediário acrescenta, no fim de X-Forwarded-For, o endereço de quem
    falou com ele. O começo da lista quem escreve é o próprio visitante, então só contam
    os últimos, um por intermediário nosso.
    """
    if trusted_proxies == 0:
        return peer
    chain = [item.strip() for item in (forwarded_for or "").split(",") if item.strip()]
    return chain[-trusted_proxies] if len(chain) >= trusted_proxies else peer


def network_code(address: str, secret: bytes) -> str:
    """Um código no lugar do IP, que é dado pessoal.

    Leva um segredo porque existem poucos IPv4: um hash simples seria desfeito testando todos.
    """
    try:
        ip = ipaddress.ip_address(address)
    except ValueError:
        network = address
    else:
        # Uma casa com IPv6 recebe bilhões de endereços: conta a rede, e não cada um
        prefix = 64 if ip.version == 6 else 32
        network = str(ipaddress.ip_network(f"{ip}/{prefix}", strict=False))
    return hmac.new(secret, network.encode(), hashlib.sha256).hexdigest()[:32]


def waiting_time(seconds: int) -> str:
    if seconds < MINUTE:
        return f"{seconds} segundo{'s' if seconds > 1 else ''}"
    if seconds < 60 * MINUTE:
        return f"{-(-seconds // MINUTE)} min"
    return f"{-(-seconds // (60 * MINUTE))} h"
