"""Configuração da aplicação, lida de variáveis de ambiente (e do .env em dev).

Tudo que muda entre ambientes (local, CI, produção) mora aqui. O resto do
código recebe um `Settings` pronto e nunca lê `os.environ` diretamente: assim
os testes conseguem criar o app com a configuração que quiserem.
"""

from functools import lru_cache
from typing import Literal

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_env: Literal["local", "test", "production"] = "local"

    # Infraestrutura (ADR 001)
    database_url: str = "postgresql+asyncpg://app:app@localhost:5432/app"
    redis_url: str = "redis://localhost:6379/0"
    queue_backend: Literal["arq", "inprocess"] = "arq"

    # Canais: opcionais até o canal ser implementado
    telegram_bot_token: SecretStr | None = None
    telegram_webhook_secret: SecretStr | None = None

    # LLM: cadeia de modelos gratuitos, separados por vírgula (ADR 001)
    llm_models: str = ""


@lru_cache
def get_settings() -> Settings:
    """Lê a configuração uma vez só e reaproveita nas próximas chamadas."""
    return Settings()
