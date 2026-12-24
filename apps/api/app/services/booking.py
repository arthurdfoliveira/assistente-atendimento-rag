"""Reserva, consulta e cancelamento, com as regras do negócio.

Nada é reservado nem cancelado de uma vez: primeiro uma proposta, que o cliente lê, e
depois a confirmação, em outra mensagem. Quem garante isso é este código, e não as
instruções do LLM.
"""

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from typing import Literal

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.moments import format_moment
from app.models import Booking, BookingProposal, BookingStatus, ProposalAction, Resource, Slot
from app.repositories import agenda
from app.repositories.agenda import CustomerKey
from app.schemas.business import BusinessConfig, ResourceType
from app.services.slots import HORIZON_DAYS

PROPOSAL_TTL = timedelta(minutes=30)

Outcome = Literal["proposed", "booked", "cancelled", "refused"]


@dataclass(frozen=True)
class SlotView:
    id: uuid.UUID
    resource: str
    type_label: str
    starts_at: datetime  # no fuso do negócio
    vacancies: int
    capacity: int

    def __str__(self) -> str:
        free = "livre" if self.capacity == 1 else f"{self.vacancies} vagas"
        return f"{self.resource} ({self.type_label}), {format_moment(self.starts_at)}, {free}"


@dataclass(frozen=True)
class BookingView:
    slot_id: uuid.UUID
    resource: str
    booking_label: str
    starts_at: datetime

    def __str__(self) -> str:
        return f"{self.booking_label}: {self.resource}, {format_moment(self.starts_at)}"


@dataclass(frozen=True)
class PendingRequest:
    """A proposta que espera o "sim" do cliente."""

    action: ProposalAction
    slot_id: uuid.UUID
    customer_name: str
    summary: str


@dataclass(frozen=True)
class ActionResult:
    """O que aconteceu, com a mensagem pronta para o cliente.

    O texto sai daqui, e não do LLM: data, hora e "agendado" não podem sair errados.
    """

    outcome: Outcome
    message: str


class CustomerAgenda:
    """A agenda vista por um cliente, em uma mensagem. Só alcança as reservas dele."""

    def __init__(
        self,
        sessions: async_sessionmaker[AsyncSession],
        customer: CustomerKey,
        business: BusinessConfig,
        now: datetime,
        message_key: str,
        conversation_id: uuid.UUID | None = None,
    ) -> None:
        self._sessions = sessions
        self._customer = customer
        self._business = business
        self._now = now.astimezone(business.zone)
        self._message_key = message_key
        self._conversation_id = conversation_id

    # --- consultas ---

    async def resources(self) -> list[tuple[str, str, str]]:
        """Nome, tipo e descrição de tudo o que dá para reservar."""
        async with self._sessions() as session:
            return [
                (item.name, self._type(item).label, item.details.get("description", ""))
                for item in await agenda.list_resources(session, self._customer.tenant_id)
            ]

    async def open_slots(self, names: Sequence[str], start: date, end: date) -> list[SlotView]:
        """Horários com vaga e ainda dentro da antecedência, de `start` até `end`."""
        first = max(start, self._now.date())
        last = min(end, self._now.date() + timedelta(days=HORIZON_DAYS))
        async with self._sessions() as session:
            wanted = {
                item.id
                for item in await agenda.list_resources(session, self._customer.tenant_id)
                if not names or item.name in names
            }
            found = await agenda.find_open_slots(
                session,
                self._customer.tenant_id,
                wanted,
                self._local(first),
                self._local(last + timedelta(days=1)),
            )
        return [
            SlotView(
                id=slot.id,
                resource=resource.name,
                type_label=self._type(resource).label,
                starts_at=slot.starts_at.astimezone(self._business.zone),
                vacancies=vacancies,
                capacity=resource.capacity,
            )
            for slot, resource, vacancies in found
            if self._has_notice(slot, self._type(resource).booking_notice_hours)
        ]

    async def my_bookings(self) -> list[BookingView]:
        async with self._sessions() as session:
            rows = await agenda.upcoming_bookings(session, self._customer, self._now)
        return [
            BookingView(
                slot_id=slot.id,
                resource=resource.name,
                booking_label=self._type(resource).booking_label,
                starts_at=slot.starts_at.astimezone(self._business.zone),
            )
            for _, slot, resource in rows
        ]

    async def pending(self) -> PendingRequest | None:
        """A proposta que espera confirmação, se houver uma válida."""
        async with self._sessions() as session:
            proposal = await agenda.get_proposal(session, self._customer)
            if proposal is None or not self._can_confirm(proposal):
                return None
            found = await agenda.get_slot(session, self._customer.tenant_id, proposal.slot_id)
        if found is None:
            return None
        verb = "agendar" if proposal.action is ProposalAction.BOOK else "cancelar"
        return PendingRequest(
            action=proposal.action,
            slot_id=proposal.slot_id,
            customer_name=proposal.customer_name,
            summary=f"{verb} {self._describe(*found)}",
        )

    # --- propostas ---

    async def propose_booking(self, slot_id: uuid.UUID, customer_name: str) -> ActionResult:
        async with self._sessions.begin() as session:
            found = await agenda.get_slot(session, self._customer.tenant_id, slot_id)
            if found is None:
                return _refused("Esse horário não está mais na agenda. Quer ver outros?")
            slot, resource = found
            if problem := await self._booking_problem(session, slot, resource):
                return problem
            await agenda.save_proposal(
                session,
                self._customer,
                ProposalAction.BOOK,
                slot.id,
                customer_name,
                self._message_key,
                self._now,
            )
        label = self._type(resource).booking_label
        return ActionResult(
            "proposed",
            f"Posso confirmar?\n\n{_capitalize(label)}: {resource.name}\n"
            f"Quando: {self._when(slot)}\nNome: {customer_name}\n\n"
            'Responda "sim" para agendar.',
        )

    async def propose_cancellation(self, slot_id: uuid.UUID) -> ActionResult:
        async with self._sessions.begin() as session:
            booking = await agenda.find_booking(session, self._customer, slot_id)
            found = await agenda.get_slot(session, self._customer.tenant_id, slot_id)
            if booking is None or found is None:
                return _refused("Não encontrei esse agendamento no seu nome.")
            slot, resource = found
            if problem := self._cancellation_problem(slot, resource):
                return problem
            await agenda.save_proposal(
                session,
                self._customer,
                ProposalAction.CANCEL,
                slot.id,
                booking.customer_name,
                self._message_key,
                self._now,
            )
        return ActionResult(
            "proposed",
            f"Quer mesmo cancelar?\n\n{_capitalize(self._describe(slot, resource))}\n\n"
            'Responda "sim" para cancelar.',
        )

    # --- confirmação ---

    async def confirm(self) -> ActionResult:
        async with self._sessions.begin() as session:
            proposal = await agenda.get_proposal(session, self._customer)
            if proposal is None or not self._can_confirm(proposal):
                return _refused(
                    "Não tenho nenhum pedido esperando confirmação. O que você quer agendar?"
                )
            # A partir daqui, ninguém mais mexe neste horário até o fim da transação
            found = await agenda.get_slot(
                session, self._customer.tenant_id, proposal.slot_id, lock=True
            )
            if found is None:
                return _refused("Esse horário não está mais na agenda. Quer ver outros?")
            slot, resource = found
            booking = await agenda.find_booking(session, self._customer, slot.id)

            if proposal.action is ProposalAction.BOOK:
                result = await self._book(session, proposal, booking, slot, resource)
            else:
                result = self._cancel(proposal, booking, slot, resource)
            if result.outcome != "refused":
                proposal.confirmed_in = self._message_key
            return result

    async def _book(
        self,
        session: AsyncSession,
        proposal: BookingProposal,
        booking: Booking | None,
        slot: Slot,
        resource: Resource,
    ) -> ActionResult:
        # Já reservado: a mesma confirmação chegou de novo, e a resposta é a mesma
        if booking is None:
            if problem := await self._booking_problem(session, slot, resource):
                return problem
            session.add(
                Booking(
                    tenant_id=self._customer.tenant_id,
                    slot_id=slot.id,
                    conversation_id=self._conversation_id,
                    channel=self._customer.channel,
                    external_chat_id=self._customer.chat_id,
                    customer_name=proposal.customer_name,
                )
            )
        notice = self._type(resource).cancel_notice_hours
        tip = f"\n\nSe precisar cancelar, avise com {notice}h de antecedência." if notice else ""
        return ActionResult(
            "booked", f"Agendado! ✅\n\n{_capitalize(self._describe(slot, resource))}{tip}"
        )

    def _cancel(
        self, proposal: BookingProposal, booking: Booking | None, slot: Slot, resource: Resource
    ) -> ActionResult:
        if booking is not None:
            if problem := self._cancellation_problem(slot, resource):
                return problem
            booking.status = BookingStatus.CANCELLED
        elif proposal.confirmed_in is None:
            return _refused("Esse agendamento já não existe mais.")
        return ActionResult("cancelled", f"Cancelado: {self._describe(slot, resource)}.")

    # --- regras ---

    async def _booking_problem(
        self, session: AsyncSession, slot: Slot, resource: Resource
    ) -> ActionResult | None:
        kind = self._type(resource)
        if await agenda.find_booking(session, self._customer, slot.id):
            return _refused(f"Você já tem este agendamento: {self._describe(slot, resource)}.")
        if not self._has_notice(slot, kind.booking_notice_hours):
            return _refused(
                "Esse horário está muito em cima da hora: o agendamento precisa de"
                f" {kind.booking_notice_hours}h de antecedência. Quer ver outros?"
            )
        if kind.limit_per_customer is not None:
            used = await agenda.count_bookings(session, self._customer, resource.type)
            if used >= kind.limit_per_customer:
                return _refused(
                    f"Cada cliente pode agendar {kind.limit_per_customer} {kind.booking_label},"
                    " e você já usou a sua. Se ela ainda não aconteceu, posso cancelar para você"
                    " escolher outro horário."
                )
        if await agenda.count_taken(session, slot.id) >= resource.capacity:
            return _refused(f"As vagas para {self._when(slot)} acabaram. Quer ver outros horários?")
        return None

    def _cancellation_problem(self, slot: Slot, resource: Resource) -> ActionResult | None:
        notice = self._type(resource).cancel_notice_hours
        if self._has_notice(slot, notice):
            return None
        return _refused(
            f"O cancelamento precisa de {notice}h de antecedência, e esse prazo já passou."
            " Fale com a nossa equipe."
        )

    def _can_confirm(self, proposal: BookingProposal) -> bool:
        if proposal.confirmed_in is not None:
            # A mesma mensagem, entregue de novo, pode repetir o resultado
            return proposal.confirmed_in == self._message_key
        fresh = self._now - proposal.created_at <= PROPOSAL_TTL
        # Na mesma mensagem, o cliente ainda não leu a proposta
        return fresh and proposal.proposed_in != self._message_key

    def _has_notice(self, slot: Slot, hours: int) -> bool:
        return slot.starts_at - self._now >= timedelta(hours=hours)

    # --- texto ---

    def _type(self, resource: Resource) -> ResourceType:
        return self._business.resource_type(resource.type)

    def _local(self, day: date) -> datetime:
        return datetime.combine(day, time.min, tzinfo=self._business.zone)

    def _when(self, slot: Slot) -> str:
        return format_moment(slot.starts_at.astimezone(self._business.zone))

    def _describe(self, slot: Slot, resource: Resource) -> str:
        return f"{self._type(resource).booking_label} ({resource.name}), {self._when(slot)}"


def _capitalize(text: str) -> str:
    # str.capitalize() passaria o resto para minúsculas, inclusive os nomes
    return text[:1].upper() + text[1:]


def _refused(message: str) -> ActionResult:
    return ActionResult("refused", message)
