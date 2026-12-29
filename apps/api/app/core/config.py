"""Configuração da aplicação, lida de variáveis de ambiente (e do .env em dev).

Tudo que muda entre ambientes (local, CI, produção) mora aqui. O resto do
código recebe um `Settings` pronto e nunca lê `os.environ` diretamente: assim
os testes conseguem criar o app com a configuração que quiserem.
"""

from functools import lru_cache
from typing import Literal
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# Duas empresas, para uma sobrecarga não derrubar todos. O Gemini vem antes por ter a
# cota maior; no Groq, cada modelo aceita umas 2 respostas por minuto e 100 chamadas por
# dia. Modelo sem chave no ambiente é ignorado.
DEFAULT_LLM_MODELS = (
    "google:gemini-3.5-flash-lite,google:gemini-3.1-flash-lite,"
    "groq:openai/gpt-oss-120b,groq:openai/gpt-oss-20b"
)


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
    # A hospedagem gratuita não roda um comando antes do deploy: a própria API atualiza o
    # banco ao iniciar. Só com uma cópia da API no ar, para duas não migrarem juntas.
    migrate_on_start: bool = False
    # Apaga conversas e reservas antigas. Zero: guarda para sempre
    retention_days: int = Field(default=0, ge=0)

    # Assina a sessão do painel. `make env` gera um; quem souber este valor entra sem senha.
    jwt_secret: SecretStr | None = None

    # Qual negócio este deploy atende
    tenant_slug: str = "default"

    # Canais: opcionais até o canal ser implementado
    telegram_bot_token: SecretStr | None = None
    telegram_webhook_secret: SecretStr | None = None

    # WhatsApp Cloud API. O canal só liga com as quatro preenchidas
    whatsapp_access_token: SecretStr | None = None
    whatsapp_phone_number_id: str | None = None
    whatsapp_app_secret: SecretStr | None = None
    whatsapp_verify_token: SecretStr | None = None
    # Ambiente de testes da 360dialog. Preenchida, vale no lugar das quatro acima
    whatsapp_sandbox_key: SecretStr | None = None

    # Onde guardar o modelo de embedding baixado (uns 130 MB, uma vez só)
    embedding_cache_dir: str = ".cache/embeddings"

    # LLM: cadeia de modelos gratuitos, separados por vírgula (ADR 001)
    llm_models: str = DEFAULT_LLM_MODELS

    # Limite de mensagens. O total protege a cota do LLM: são umas 1.200 chamadas por dia,
    # e cada resposta usa 2 ou 3.
    limit_visitor_minute: int = Field(default=8, ge=1)
    limit_visitor_day: int = Field(default=40, ge=1)
    limit_ip_minute: int = Field(default=20, ge=1)
    limit_ip_day: int = Field(default=120, ge=1)
    limit_total_day: int = Field(default=300, ge=1)
    # Quantos servidores nossos ficam entre o visitante e a API. Errar para mais deixa o
    # visitante inventar o próprio IP; para menos, todos parecem ter o mesmo.
    trusted_proxies: int = Field(default=0, ge=0)

    # Acompanhamento no Logfire. Vazio: nada é enviado
    logfire_token: SecretStr | None = None

    @field_validator("database_url")
    @classmethod
    def accept_provider_url(cls, value: str) -> str:
        return to_asyncpg(value)

    @field_validator("llm_models", mode="before")
    @classmethod
    def empty_uses_default(cls, value: object) -> object:
        # `LLM_MODELS=` vazio no .env quer dizer "não escolhi", e não "nenhum modelo"
        if isinstance(value, str) and not value.strip():
            return DEFAULT_LLM_MODELS
        return value

    @field_validator(
        "telegram_bot_token",
        "telegram_webhook_secret",
        "whatsapp_access_token",
        "whatsapp_phone_number_id",
        "whatsapp_app_secret",
        "whatsapp_verify_token",
        "whatsapp_sandbox_key",
        "jwt_secret",
        "logfire_token",
        mode="before",
    )
    @classmethod
    def empty_as_none(cls, value: object) -> object:
        # `TELEGRAM_BOT_TOKEN=` vazio no .env viraria SecretStr(""), e o canal
        # pareceria configurado. Com segredo vazio, um header vazio passaria
        # na validação do webhook. Vazio tem de significar "não configurado".
        if isinstance(value, str) and not value.strip():
            return None
        return value


def to_asyncpg(url: str) -> str:
    """Aceita o endereço como o provedor do banco mostra, para copiar e colar sem editar."""
    parts = urlsplit(url)
    if parts.scheme not in ("postgres", "postgresql"):
        return url
    options = dict(parse_qsl(parts.query))
    # O asyncpg chama de `ssl` e não conhece `channel_binding`
    options.pop("channel_binding", None)
    if ssl := options.pop("sslmode", None):
        options["ssl"] = ssl
    # O endereço com "-pooler" divide conexões entre clientes, e os comandos que o asyncpg
    # deixa preparados na conexão se perderiam. Uma API só não precisa dele.
    host = parts.netloc.replace("-pooler.", ".") if "neon.tech" in parts.netloc else parts.netloc
    return urlunsplit(("postgresql+asyncpg", host, parts.path, urlencode(options), ""))


@lru_cache
def get_settings() -> Settings:
    """Lê a configuração uma vez só e reaproveita nas próximas chamadas."""
    return Settings()
