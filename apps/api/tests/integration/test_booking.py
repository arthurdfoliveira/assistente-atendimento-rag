"""As regras da agenda contra o Postgres real."""

import asyncio
from collections.abc import Sequence
from datetime import UTC, date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.models import Booking, BookingStatus, Resource, Slot, Tenant
from app.repositories.agenda import CustomerKey
from app.schemas.business import BusinessConfig
from app.services import slots
from app.services.booking import ActionResult, CustomerAgenda, SlotView
from app.services.openings import next_openings

Sessions = async_sessionmaker[AsyncSession]

ZONE = ZoneInfo("America/Sao_Paulo")
NOW = datetime(2027, 1, 4, 8, 0, tzinfo=ZONE)  # segunda-feira
CONFIG: dict[str, Any] = {
    "description": "uma barbearia",
    "tone": "Direto",
    "timezone": "America/Sao_Paulo",
    "human_support_hours": [{"days": ["seg"], "opens": "09:00", "closes": "18:00"}],
    "closed_dates": ["2027-01-06"],
    "resource_types": [
        {
            "key": "corte",
            "label": "barbeiro",
            "booking_label": "corte",
            "booking_notice_hours": 2,
            "cancel_notice_hours": 12,
        },
        {
            "key": "curso",
            "label": "curso",
            "booking_label": "aula grátis",
            "limit_per_customer": 1,
        },
    ],
}


def schedule(days: Sequence[str], *times: str) -> dict[str, Any]:
    return {
        "description": "",
        "duration_minutes": 60,
        "schedule": [{"days": list(days), "starts_at": list(times)}],
    }


@pytest.fixture
async def tenant(sessions: Sessions) -> Tenant:
    everyday = ["seg", "ter", "qua", "qui", "sex", "sab", "dom"]
    async with sessions.begin() as session:
        tenant = Tenant(slug="barbearia", name="Barbearia", config=CONFIG)
        session.add(tenant)
        await session.flush()
        session.add_all(
            [
                Resource(
                    tenant_id=tenant.id,
                    type="corte",
                    name="João",
                    capacity=1,
                    details=schedule(everyday, "09:00", "18:00", "22:30"),
                ),
                Resource(
                    tenant_id=tenant.id,
                    type="curso",
                    name="Barba",
                    capacity=3,
                    details=schedule(["ter", "qui"], "19:00"),
                ),
            ]
        )
        await session.flush()
        await slots.refresh(session, tenant, NOW)
    return tenant


class Client:
    """Um cliente conversando. Cada chamada de `say` é uma mensagem nova."""

    def __init__(self, sessions: Sessions, tenant: Tenant, chat: str = "1") -> None:
        self.sessions = sessions
        self.key = CustomerKey(tenant.id, "telegram", chat)
        self.business = BusinessConfig.from_tenant(tenant.name, tenant.config)
        self.messages = 0

    def say(self, now: datetime = NOW, message: str | None = None) -> CustomerAgenda:
        self.messages += 1
        return CustomerAgenda(
            self.sessions, self.key, self.business, now, message or f"m{self.messages}"
        )

    async def slot(self, name: str = "João", day: int = 5, hour: int = 18) -> SlotView:
        found = await self.say().open_slots([name], date(2027, 1, day), date(2027, 1, day))
        return next(slot for slot in found if slot.starts_at.hour == hour)

    async def book(self, slot: SlotView, now: datetime = NOW) -> ActionResult:
        proposal = await self.say(now).propose_booking(slot.id, "Maria")
        return proposal if proposal.outcome == "refused" else await self.say(now).confirm()


@pytest.fixture
def client(sessions: Sessions, tenant: Tenant) -> Client:
    return Client(sessions, tenant)


async def count_confirmed(sessions: Sessions) -> int:
    async with sessions() as session:
        query = select(func.count()).where(Booking.status == BookingStatus.CONFIRMED)
        return (await session.scalars(query)).one()


# --- horários ---


async def test_horario_e_do_fuso_do_negocio(sessions: Sessions, client: Client) -> None:
    slot = await client.slot(hour=22)

    assert str(slot) == "João (barbeiro), terça-feira, 05/01, às 22h30, livre"
    async with sessions() as session:
        stored = await session.get_one(Slot, slot.id)
    # 22h30 em São Paulo já é o dia seguinte em UTC
    assert stored.starts_at == datetime(2027, 1, 6, 1, 30, tzinfo=UTC)


async def test_respeita_datas_fechadas_e_o_alcance_da_agenda(client: Client) -> None:
    found = await client.say().open_slots([], date(2027, 1, 1), date(2027, 12, 31))
    days = {slot.starts_at.date() for slot in found}

    assert date(2027, 1, 6) not in days
    assert min(days) == NOW.date()
    assert max(days) == NOW.date() + timedelta(days=slots.HORIZON_DAYS)


async def test_horario_em_cima_da_hora_nao_e_oferecido(client: Client) -> None:
    # São 8h, e o corte das 9h precisa de 2h de antecedência
    found = await client.say().open_slots(["João"], NOW.date(), NOW.date())

    assert [slot.starts_at.hour for slot in found] == [18, 22]


async def test_atualizar_de_novo_mantem_reservas_e_segue_a_grade(
    sessions: Sessions, client: Client, tenant: Tenant
) -> None:
    booked = await client.slot(hour=18)
    assert (await client.book(booked)).outcome == "booked"

    async with sessions.begin() as session:
        resource = (await session.scalars(select(Resource).where(Resource.name == "João"))).one()
        resource.details = schedule(["ter"], "10:00")
        await session.flush()
        for _ in range(2):
            await slots.refresh(session, tenant, NOW)
        query = select(Slot.starts_at).where(Slot.resource_id == resource.id)
        starts = [item.astimezone(ZONE) for item in await session.scalars(query)]

    assert sorted((start.day, start.hour) for start in starts) == [(5, 10), (5, 18), (12, 10)]


# --- proposta e confirmação ---


async def test_so_agenda_depois_de_confirmar(sessions: Sessions, client: Client) -> None:
    slot = await client.slot()

    proposal = await client.say().propose_booking(slot.id, "Maria")
    assert proposal.outcome == "proposed"
    assert "Corte: João\nQuando: terça-feira, 05/01, às 18h\nNome: Maria" in proposal.message
    assert await count_confirmed(sessions) == 0

    assert "corte (João)" in str(await client.say().pending())
    result = await client.say().confirm()
    assert result.outcome == "booked"
    assert "Corte (João), terça-feira, 05/01, às 18h" in result.message
    assert "12h de antecedência" in result.message
    assert await count_confirmed(sessions) == 1


async def test_nao_da_para_propor_e_confirmar_na_mesma_mensagem(
    sessions: Sessions, client: Client
) -> None:
    slot = await client.slot()
    message = client.say(message="a-mesma")

    await message.propose_booking(slot.id, "Maria")

    assert (await message.confirm()).outcome == "refused"
    assert await count_confirmed(sessions) == 0


async def test_confirmar_sem_proposta_ou_fora_do_prazo(sessions: Sessions, client: Client) -> None:
    assert (await client.say().confirm()).outcome == "refused"

    await client.say().propose_booking((await client.slot()).id, "Maria")
    late = client.say(NOW + timedelta(minutes=31))

    assert await late.pending() is None
    assert (await late.confirm()).outcome == "refused"
    assert await count_confirmed(sessions) == 0


async def test_mesma_confirmacao_entregue_de_novo_da_a_mesma_resposta(
    sessions: Sessions, client: Client
) -> None:
    await client.say().propose_booking((await client.slot()).id, "Maria")

    first = await client.say(message="sim").confirm()
    again = await client.say(message="sim").confirm()
    other = await client.say(message="sim, de novo").confirm()

    assert first == again
    assert other.outcome == "refused"
    assert await count_confirmed(sessions) == 1


# --- lotação e regras ---


async def test_vinte_pessoas_disputam_a_ultima_vaga(sessions: Sessions, tenant: Tenant) -> None:
    clients = [Client(sessions, tenant, chat=str(number)) for number in range(20)]
    slot = await clients[0].slot()
    for client in clients:
        assert (await client.say().propose_booking(slot.id, "Maria")).outcome == "proposed"

    results = await asyncio.gather(*(client.say().confirm() for client in clients))

    assert sorted(result.outcome for result in results) == ["booked"] + ["refused"] * 19
    assert all("acabaram" in item.message for item in results if item.outcome == "refused")
    assert await count_confirmed(sessions) == 1


async def test_vagas_diminuem_e_o_horario_cheio_some(sessions: Sessions, tenant: Tenant) -> None:
    clients = [Client(sessions, tenant, chat=str(number)) for number in range(4)]

    for left, client in zip((3, 2, 1), clients, strict=False):
        slot = await client.slot("Barba", hour=19)
        assert slot.vacancies == left
        assert (await client.book(slot)).outcome == "booked"

    found = await clients[3].say().open_slots(["Barba"], date(2027, 1, 5), date(2027, 1, 5))
    assert found == []


async def test_limite_por_cliente_vale_ate_para_reserva_passada(client: Client) -> None:
    assert (await client.book(await client.slot("Barba", day=5, hour=19))).outcome == "booked"

    after = datetime(2027, 1, 7, 8, tzinfo=ZONE)
    refused = await client.book(await client.slot("Barba", day=7, hour=19), now=after)

    assert refused.outcome == "refused"
    assert "1 aula grátis" in refused.message


async def test_antecedencia_e_conferida_de_novo_na_confirmacao(client: Client) -> None:
    slot = await client.slot(day=4, hour=18)
    await client.say(slot.starts_at - timedelta(hours=2, minutes=5)).propose_booking(slot.id, "M")

    result = await client.say(slot.starts_at - timedelta(hours=1, minutes=50)).confirm()

    assert result.outcome == "refused"
    assert "2h de antecedência" in result.message


# --- cancelamento ---


async def test_cancelar_devolve_a_vaga_e_o_limite(sessions: Sessions, client: Client) -> None:
    slot = await client.slot("Barba", hour=19)
    await client.book(slot)

    assert (await client.say().propose_cancellation(slot.id)).outcome == "proposed"
    assert await count_confirmed(sessions) == 1
    first = await client.say(message="sim").confirm()
    again = await client.say(message="sim").confirm()

    assert (first.outcome, first) == ("cancelled", again)
    assert await client.say().my_bookings() == []
    assert (await client.book(await client.slot("Barba", hour=19))).outcome == "booked"


async def test_cancelamento_fora_do_prazo_e_recusado(sessions: Sessions, client: Client) -> None:
    slot = await client.slot()
    await client.book(slot)

    result = await client.say(slot.starts_at - timedelta(hours=11)).propose_cancellation(slot.id)

    assert result.outcome == "refused"
    assert await count_confirmed(sessions) == 1


async def test_um_cliente_nao_alcanca_a_reserva_de_outro(
    sessions: Sessions, tenant: Tenant, client: Client
) -> None:
    slot = await client.slot()
    await client.book(slot)
    stranger = Client(sessions, tenant, chat="outro")

    assert await stranger.say().my_bookings() == []
    assert (await stranger.say().propose_cancellation(slot.id)).outcome == "refused"
    assert (await stranger.say().confirm()).outcome == "refused"
    assert [str(item) for item in await client.say().my_bookings()] == [
        "corte: João, terça-feira, 05/01, às 18h"
    ]


async def test_um_negocio_nao_reserva_horario_de_outro(sessions: Sessions, client: Client) -> None:
    slot = await client.slot()
    async with sessions.begin() as session:
        other = Tenant(slug="outro", name="Outro", config=CONFIG)
        session.add(other)

    assert (await Client(sessions, other).book(slot)).outcome == "refused"


# --- sugestões da página ---


async def test_proximos_horarios_um_por_recurso(sessions: Sessions, tenant: Tenant) -> None:
    async with sessions() as session:
        # Segunda, 8h. O corte pede 2 horas de antecedência: o das 9h já não dá
        found = await next_openings(session, tenant, NOW)

    assert [(item.resource, item.when, item.vacancies) for item in found] == [
        ("João", "segunda-feira, 04/01, às 18h", 1),
        ("Barba", "terça-feira, 05/01, às 19h", 3),
    ]
    assert found[1].message == "Quero agendar aula grátis: Barba, terça-feira, 05/01, às 19h"


async def test_horario_lotado_nao_e_sugerido(
    sessions: Sessions, tenant: Tenant, client: Client
) -> None:
    await client.book(await client.slot(day=4))

    async with sessions() as session:
        found = await next_openings(session, tenant, NOW)

    assert found[0].when == "segunda-feira, 04/01, às 22h30"
