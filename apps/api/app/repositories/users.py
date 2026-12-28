import uuid

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import User


async def find_by_email(session: AsyncSession, email: str) -> User | None:
    return (await session.scalars(select(User).where(User.email == email))).one_or_none()


async def get(session: AsyncSession, user_id: uuid.UUID) -> User | None:
    return await session.get(User, user_id)


async def save(
    session: AsyncSession, tenant_id: uuid.UUID, email: str, name: str, password_hash: str
) -> None:
    """Cria o usuário ou, se o e-mail já existir, troca o nome e a senha."""
    changes = {"name": name, "password_hash": password_hash}
    await session.execute(
        insert(User)
        .values(tenant_id=tenant_id, email=email, **changes)
        .on_conflict_do_update(index_elements=["email"], set_=changes)
    )
