from io import BytesIO

import pytest
from pypdf import PdfWriter

from app.rag.extraction import DocumentError, extract_text


def make_pdf(text: str) -> bytes:
    """O menor PDF com texto que dá para escrever à mão."""
    stream = f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET".encode()
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R"
        b" /Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length %d >>\nstream\n%b\nendstream" % (len(stream), stream),
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    body = b"%PDF-1.4\n"
    offsets = []
    for number, content in enumerate(objects, start=1):
        offsets.append(len(body))
        body += b"%d 0 obj\n%b\nendobj\n" % (number, content)
    table = b"".join(b"%010d 00000 n \n" % offset for offset in offsets)
    return (
        body
        + b"xref\n0 6\n0000000000 65535 f \n"
        + table
        + b"trailer\n<< /Size 6 /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF" % len(body)
    )


def make_scanned_pdf() -> bytes:
    writer = PdfWriter()
    writer.add_blank_page(width=200, height=200)
    output = BytesIO()
    writer.write(output)
    return output.getvalue()


def test_markdown_com_acento_e_marca_do_windows() -> None:
    assert extract_text("Preços.MD", "\ufeff# Preços\n".encode()) == "# Preços"


def test_pdf_com_texto() -> None:
    assert extract_text("tabela.pdf", make_pdf("Plano mensal: 100")) == "Plano mensal: 100"


def test_caractere_nulo_e_removido() -> None:
    assert extract_text("a.txt", b"a\x00b") == "ab"


@pytest.mark.parametrize(
    ("filename", "data", "message"),
    [
        ("foto.png", b"...", "Formato não aceito"),
        ("sem-extensao", b"...", "Formato não aceito"),
        ("vazio.md", b"  \n", "Nenhum texto"),
        ("escaneado.pdf", make_scanned_pdf(), "escaneado"),
        ("quebrado.pdf", b"isso nao e um pdf", "ler o PDF"),
        ("latin1.md", "preço".encode("latin-1"), "UTF-8"),
    ],
)
def test_arquivo_inutilizavel_da_erro_claro(filename: str, data: bytes, message: str) -> None:
    with pytest.raises(DocumentError, match=message):
        extract_text(filename, data)
