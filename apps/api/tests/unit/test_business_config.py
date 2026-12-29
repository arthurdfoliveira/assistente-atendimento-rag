from datetime import time
from typing import Any

import pytest
import yaml
from pydantic import ValidationError

from app.schemas.business import BusinessConfig, contrast

VALID = """
name: Barbearia Teste
description: uma barbearia
tone: Direto
timezone: America/Sao_Paulo
human_support_hours:
  - {days: [seg, sab], opens: "09:00", closes: "18:00"}
resource_types:
  - {key: barbeiro, label: barbeiro, booking_label: corte}
resources:
  - name: João
    type: barbeiro
    capacity: 1
    duration_minutes: 30
    schedule: [{days: [seg], starts_at: ["09:00", "09:30"]}]
"""


def load(text: str = VALID, **changes: Any) -> BusinessConfig:
    return BusinessConfig.model_validate(yaml.safe_load(text) | changes)


def test_outro_nicho_usa_o_mesmo_formato() -> None:
    config = load()

    assert config.resources[0].schedule[0].starts_at == [time(9), time(9, 30)]
    assert config.zone.key == "America/Sao_Paulo"


@pytest.mark.parametrize(
    ("text", "message"),
    [
        (VALID.replace('"18:00"', "18:00"), "entre aspas"),
        (VALID.replace('"18:00"', '"08:00"'), "depois do de abrir"),
        (VALID.replace("Sao_Paulo", "Sao_Paullo"), "fuso desconhecido"),
        (VALID.replace("type: barbeiro", "type: barbero"), "tipo desconhecido"),
        (VALID.replace("capacity: 1", "capacity: 0"), "greater than 0"),
        (VALID.replace("tone:", "tom:"), "tom"),
        (VALID.replace("days: [seg]", "days: [segunda]"), "seg"),
    ],
)
def test_erro_no_arquivo_e_apontado(text: str, message: str) -> None:
    with pytest.raises(ValidationError, match=message):
        load(text)


def test_recurso_repetido_e_recusado() -> None:
    resource = yaml.safe_load(VALID)["resources"][0]

    with pytest.raises(ValidationError, match="recurso repetido: João"):
        load(resources=[resource, resource])


@pytest.mark.parametrize("color", ["#0f2a5c", "laranja", "#fff"])
def test_cor_ilegivel_ou_mal_escrita_e_recusada(color: str) -> None:
    with pytest.raises(ValidationError, match="color"):
        load(brand={"color": color})


def test_contraste_segue_a_conta_da_wcag() -> None:
    assert contrast("#000000", "#ffffff") == pytest.approx(21)
    assert load(brand={"color": "#ff5224"}).brand.greeting == "Como posso ajudar?"
