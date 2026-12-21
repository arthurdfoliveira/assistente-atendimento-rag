import pytest

from app.core.config import Settings


@pytest.mark.parametrize("vazio", ["", "   "])
def test_segredos_vazios_viram_none(vazio: str) -> None:
    settings = Settings(telegram_bot_token=vazio, telegram_webhook_secret=vazio)

    assert settings.telegram_bot_token is None
    assert settings.telegram_webhook_secret is None


def test_segredos_vazios_vindos_do_ambiente_viram_none(monkeypatch: pytest.MonkeyPatch) -> None:
    # É assim que chegam do .env: `TELEGRAM_BOT_TOKEN=` sem valor
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "")
    monkeypatch.setenv("TELEGRAM_WEBHOOK_SECRET", "")

    settings = Settings(_env_file=None)

    assert settings.telegram_bot_token is None
    assert settings.telegram_webhook_secret is None


def test_segredo_preenchido_e_mantido() -> None:
    settings = Settings(telegram_bot_token="123:abc")

    assert settings.telegram_bot_token is not None
    assert settings.telegram_bot_token.get_secret_value() == "123:abc"
