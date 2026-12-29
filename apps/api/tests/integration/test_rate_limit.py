"""O limite de mensagens, com Redis real."""

import asyncio
from collections.abc import AsyncIterator, Callable

import pytest
from redis.asyncio import Redis

from app.core.config import Settings
from app.services.rate_limit import DAY, RateLimitedError, RateLimiter, Scope

MakeLimiter = Callable[..., RateLimiter]


@pytest.fixture
async def redis(redis_url: str) -> AsyncIterator[Redis]:
    client = Redis.from_url(redis_url)
    await client.flushdb()
    yield client
    await client.aclose()


@pytest.fixture
def limiter(redis: Redis) -> MakeLimiter:
    def make(**limits: int) -> RateLimiter:
        loose = {
            f"limit_{name}": 1000
            for name in ("visitor_minute", "visitor_day", "ip_minute", "ip_day", "total_day")
        }
        return RateLimiter(redis, Settings(app_env="test", **{**loose, **limits}))  # type: ignore[arg-type]

    return make


async def blocked(limiter: RateLimiter, key: str, visitor: str, ip: str | None = None) -> Scope:
    with pytest.raises(RateLimitedError) as error:
        await limiter.spend(key, visitor, ip)
    assert 0 < error.value.retry_after <= DAY
    return error.value.scope


@pytest.mark.parametrize(
    ("limit", "scope"),
    [
        ("limit_visitor_minute", Scope.BURST),
        ("limit_visitor_day", Scope.DAY),
        ("limit_ip_minute", Scope.BURST),
        ("limit_ip_day", Scope.DAY),
        ("limit_total_day", Scope.TOTAL),
    ],
)
async def test_cada_limite_barra(limiter: MakeLimiter, limit: str, scope: Scope) -> None:
    strict = limiter(**{limit: 2})
    await strict.spend("1", "ana", "casa")
    await strict.spend("2", "ana", "casa")

    assert await blocked(strict, "3", "ana", "casa") is scope


async def test_cada_visitante_tem_o_seu_limite(limiter: MakeLimiter) -> None:
    strict = limiter(limit_visitor_minute=1)
    await strict.spend("1", "ana")
    await blocked(strict, "2", "ana")

    await strict.spend("3", "beto")


async def test_apagar_o_cookie_nao_zera_o_limite_do_ip(limiter: MakeLimiter) -> None:
    strict = limiter(limit_visitor_minute=1, limit_ip_minute=2)
    await strict.spend("1", "cookie-1", "casa")
    await strict.spend("2", "cookie-2", "casa")

    await blocked(strict, "3", "cookie-3", "casa")
    await strict.spend("4", "cookie-4", "outra-casa")


async def test_libera_quando_a_janela_termina(limiter: MakeLimiter, redis: Redis) -> None:
    strict = limiter(limit_visitor_minute=1)
    await strict.spend("1", "ana")
    await blocked(strict, "2", "ana")

    # Encurta a janela, em vez de esperar um minuto
    await redis.expire("limit:default:visitor:ana:m", 1)
    await asyncio.sleep(1.1)

    await strict.spend("3", "ana")


async def test_mensagem_recusada_nao_gasta_o_total_de_todos(limiter: MakeLimiter) -> None:
    strict = limiter(limit_visitor_minute=1, limit_total_day=2)
    await strict.spend("1", "ana")
    for number in range(5):
        await blocked(strict, f"r{number}", "ana")

    await strict.spend("2", "beto")


async def test_a_mesma_mensagem_conta_uma_vez(limiter: MakeLimiter) -> None:
    # A fila tenta de novo quando a resposta falha
    strict = limiter(limit_visitor_minute=1)
    for _ in range(3):
        await strict.spend("1", "ana")

    await blocked(strict, "2", "ana")


async def test_ao_mesmo_tempo_nao_passa_do_limite(limiter: MakeLimiter) -> None:
    strict = limiter(limit_visitor_minute=3)
    results = await asyncio.gather(
        *(strict.spend(str(number), "ana") for number in range(20)), return_exceptions=True
    )

    assert sum(result is None for result in results) == 3


async def test_nada_fica_guardado_por_mais_de_um_dia(limiter: MakeLimiter, redis: Redis) -> None:
    await limiter().spend("1", "ana", "casa")

    keys = await redis.keys("*")
    assert len(keys) == 6
    for key in keys:
        assert 0 < await redis.ttl(key) <= DAY
