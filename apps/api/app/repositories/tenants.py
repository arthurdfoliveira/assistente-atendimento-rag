from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Tenant


async def get_or_create(session: AsyncSession, slug: str) -> Tenant:
    # ON CONFLICT DO NOTHING em vez de "consulta e depois insere": dois processos
    # poderiam consultar juntos, não achar nada e inserir os dois.
    await session.execute(
        insert(Tenant).values(slug=slug, name=slug).on_conflict_do_nothing(index_elements=["slug"])
    )
    return (await session.scalars(select(Tenant).where(Tenant.slug == slug))).one()


async def find(session: AsyncSession, slug: str) -> Tenant | None:
    return (await session.scalars(select(Tenant).where(Tenant.slug == slug))).one_or_none()
