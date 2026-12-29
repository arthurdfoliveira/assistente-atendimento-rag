"""Configuração do negócio: tudo o que muda de um cliente para outro.

Vem de seed/<nicho>/negocio.yaml. Um erro no arquivo é apontado aqui, antes de
chegar ao banco.
"""

from datetime import date, time
from enum import StrEnum
from typing import Annotated, Any, Self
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
    # Antecedência mínima, em horas, para agendar e para cancelar pelo assistente
    booking_notice_hours: int = Field(default=0, ge=0)
    cancel_notice_hours: int = Field(default=0, ge=0)
    # Quantas reservas cada cliente pode ter no total. Vazio: sem limite
    limit_per_customer: int | None = Field(default=None, gt=0)


class ResourceConfig(_Config):
    type: Text
    name: Text
    description: str = ""
    capacity: int = Field(gt=0)
    duration_minutes: int = Field(gt=0, le=24 * 60)
    schedule: list[WeeklySchedule] = Field(min_length=1)


# Fundo das telas. A cor do negócio vira botão e destaque sobre ele
BACKGROUND = "#0e0d0c"
MIN_CONTRAST = 4.5


def _readable_color(value: str) -> str:
    if contrast(value, BACKGROUND) < MIN_CONTRAST:
        raise ValueError("cor escura demais: não daria para ler sobre o fundo das telas")
    return value


def contrast(first: str, second: str) -> float:
    """A conta da WCAG: 4,5 é o mínimo para um texto ser lido com conforto."""

    def luminance(color: str) -> float:
        channels = [int(color[start : start + 2], 16) / 255 for start in (1, 3, 5)]
        red, green, blue = (
            item / 12.92 if item <= 0.04045 else ((item + 0.055) / 1.055) ** 2.4
            for item in channels
        )
        return 0.2126 * red + 0.7152 * green + 0.0722 * blue

    dark, light = sorted((luminance(first), luminance(second)))
    return (light + 0.05) / (dark + 0.05)


Color = Annotated[str, Field(pattern=r"^#[0-9a-fA-F]{6}$"), AfterValidator(_readable_color)]


class Brand(_Config):
    """A cara do negócio no chat do site e no painel."""

    color: Color = "#d6cfc7"
    greeting: Text = "Como posso ajudar?"
    # Perguntas prontas, para quem não sabe por onde começar
    suggestions: list[Annotated[str, Field(min_length=1, max_length=80)]] = Field(
        default=["Qual o horário de funcionamento?", "Quanto custa?", "Quero agendar"], max_length=4
    )
    # O conteúdo de logo.svg, que o seed lê da pasta do negócio
    logo: str = Field(default="", max_length=20_000)


class BusinessConfig(_Config):
    name: Text
    # Completa "você atende os clientes de ...": o que o negócio é
    description: Text
    tone: Text
    timezone: Timezone
    human_support_hours: list[OpeningHours] = Field(min_length=1)
    brand: Brand = Brand()
    # Aviso extra ao passar para um atendente, por exemplo em uma demonstração
    support_notice: str = ""
    # Datas sem agendamento, como feriados
    closed_dates: list[date] = []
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

    @classmethod
    def from_tenant(cls, name: str, config: dict[str, Any]) -> Self:
        """Remonta a configuração guardada no banco, sem os recursos, que têm tabela."""
        return cls.model_validate({"name": name, **config})

    def resource_type(self, key: str) -> ResourceType:
        return next(item for item in self.resource_types if item.key == key)

    @property
    def zone(self) -> ZoneInfo:
        return ZoneInfo(self.timezone)
