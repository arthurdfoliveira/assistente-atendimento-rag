"""Transforma o arquivo enviado em texto."""

from io import BytesIO
from pathlib import PurePath

from pypdf import PdfReader
from pypdf.errors import PyPdfError

SUPPORTED_SUFFIXES = {".pdf", ".md", ".txt"}


class DocumentError(Exception):
    """O arquivo não pode ser usado. A mensagem é escrita para quem o enviou."""


def extract_text(filename: str, data: bytes) -> str:
    match PurePath(filename).suffix.lower():
        case ".md" | ".txt":
            text = _decode(data)
        case ".pdf":
            text = _read_pdf(data)
        case suffix:
            raise DocumentError(f"Formato não aceito: {suffix or 'sem extensão'}. Use PDF ou .md.")

    # O Postgres recusa o caractere nulo, que alguns PDFs trazem no texto
    text = text.replace("\x00", "").strip()
    if not text:
        raise DocumentError("Nenhum texto encontrado. Se for um PDF escaneado, envie o texto.")
    return text


def _decode(data: bytes) -> str:
    try:
        # utf-8-sig descarta a marca invisível que o Windows põe no início
        return data.decode("utf-8-sig")
    except UnicodeDecodeError as error:
        raise DocumentError("O arquivo não está em UTF-8. Salve de novo com essa opção.") from error


def _read_pdf(data: bytes) -> str:
    try:
        return "\n\n".join(page.extract_text() for page in PdfReader(BytesIO(data)).pages)
    except PyPdfError as error:
        raise DocumentError("Não foi possível ler o PDF. Ele pode ter senha ou defeito.") from error
