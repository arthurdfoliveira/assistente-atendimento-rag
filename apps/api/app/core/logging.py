import logging


def configure_logging() -> None:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")

    # O httpx2 registra a URL completa de cada requisição em nível INFO. Na API
    # do Telegram a URL contém o token do bot, então esse log vazaria o segredo.
    logging.getLogger("httpx2").setLevel(logging.WARNING)

    # O arq registra em INFO os argumentos de cada job, ou seja, o que o cliente
    # escreveu. Conversa é dado pessoal e não vai para o log.
    logging.getLogger("arq.worker").setLevel(logging.WARNING)

    # Uma linha por chamada ao LLM, sem utilidade no dia a dia
    for name in ("httpx", "google_genai"):
        logging.getLogger(name).setLevel(logging.WARNING)
