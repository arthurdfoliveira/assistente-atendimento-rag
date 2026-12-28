"""O chat do site, em que o próprio navegador busca as respostas."""


class WebChannel:
    name = "web"

    async def send_text(self, chat_id: str, text: str) -> None:
        """Não há para onde enviar: a mensagem fica no banco, e a página a busca de lá."""
