import json
from pathlib import Path
from typing import Any

import pytest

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
