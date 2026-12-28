import json
from pathlib import Path
from typing import Any

import pytest
from pydantic_ai import models

# Trava de segurança: nenhum teste chama um LLM de verdade, nem por engano
models.ALLOW_MODEL_REQUESTS = False

FIXTURES = Path(__file__).parent / "fixtures"


def load_fixture(path: str) -> dict[str, Any]:
    """Carrega um payload de exemplo, como `telegram/mensagem_texto.json`."""
    data: dict[str, Any] = json.loads((FIXTURES / path).read_text(encoding="utf-8"))
    return data


@pytest.fixture
def telegram_texto() -> dict[str, Any]:
    return load_fixture("telegram/mensagem_texto.json")


@pytest.fixture
def telegram_sticker() -> dict[str, Any]:
    return load_fixture("telegram/sticker.json")


@pytest.fixture
def whatsapp_textos() -> dict[str, Any]:
    return load_fixture("whatsapp/mensagens_texto.json")
