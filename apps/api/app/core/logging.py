import logging


def configure_logging() -> None:
    # O httpx2 registra a URL completa de cada requisição em nível INFO. Na API
    # do Telegram a URL contém o token do bot, então esse log vazaria o segredo.
    logging.getLogger("httpx2").setLevel(logging.WARNING)
