"""Configuração do negócio: tudo o que muda de um cliente para outro.

Vem de seed/<nicho>/negocio.yaml. Um erro no arquivo é apontado aqui, antes de
chegar ao banco.
"""

from datetime import time
from enum import StrEnum
from typing import Annotated, Self
from zoneinfo import ZoneInfo, available_timezones

from pydantic import AfterValidator, BaseModel, BeforeValidator, ConfigDict, Field, model_validator


class Weekday(StrEnum):
    MONDAY = "seg"
    TUESDAY = "ter"
    WEDNESDAY = "qua"
    THURSDAY = "qui"
    FRIDAY = "sex"
    SATURDAY = "sab"
    SUNDAY = "dom"


def _require_quoted(value: object) -> object:
    # Sem aspas, o YAML lê 18:00 como o número 1080 (base 60), e o Pydantic
    # aceitaria como 1080 segundos: 00:18. Melhor recusar.
    if isinstance(value, int):
        raise ValueError('escreva o horário entre aspas, como "18:00"')
    return value


def _known_timezone(value: str) -> str:
    if value not in available_timezones():
        raise ValueError(f"fuso desconhecido: {value}")
    return value


ClockTime = Annotated[time, BeforeValidator(_require_quoted)]
Timezone = Annotated[str, AfterValidator(_known_timezone)]
Text = Annotated[str, Field(min_length=1)]


class _Config(BaseModel):
    # Recusa campo desconhecido: um erro de digitação não pode ser ignorado
    model_config = ConfigDict(extra="forbid")


class OpeningHours(_Config):
    days: list[Weekday] = Field(min_length=1)
    opens: ClockTime
    closes: ClockTime

    @model_validator(mode="after")
    def closes_after_opening(self) -> Self:
        if self.closes <= self.opens:
            raise ValueError("o horário de fechar deve ser depois do de abrir")
        return self


class WeeklySchedule(_Config):
    """Repete toda semana: cada dia da lista, em cada horário da lista."""

    days: list[Weekday] = Field(min_length=1)
    starts_at: list[ClockTime] = Field(min_length=1)


class ResourceType(_Config):
    """Uma espécie de coisa reservável, com o nome que o cliente entende."""

    key: Text
    label: Text
    booking_label: Text


class ResourceConfig(_Config):
    type: Text
    name: Text
    description: str = ""
    capacity: int = Field(gt=0)
    duration_minutes: int = Field(gt=0, le=24 * 60)
    schedule: list[WeeklySchedule] = Field(min_length=1)


class BusinessConfig(_Config):
    name: Text
    # Completa "você atende os clientes de ...": o que o negócio é
    description: Text
    tone: Text
    timezone: Timezone
    human_support_hours: list[OpeningHours] = Field(min_length=1)
    resource_types: list[ResourceType] = []
    resources: list[ResourceConfig] = []

    @model_validator(mode="after")
    def resources_are_consistent(self) -> Self:
        known = {resource_type.key for resource_type in self.resource_types}
        seen: set[tuple[str, str]] = set()
        for resource in self.resources:
            if resource.type not in known:
                raise ValueError(f"{resource.name}: tipo desconhecido: {resource.type}")
            if (resource.type, resource.name) in seen:
                raise ValueError(f"recurso repetido: {resource.name}")
            seen.add((resource.type, resource.name))
        return self

    @property
    def zone(self) -> ZoneInfo:
        return ZoneInfo(self.timezone)
