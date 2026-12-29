from fastapi import APIRouter

from app.repositories import tenants
from app.routers.deps import SessionsDep, SettingsDep
from app.schemas.business import Brand, BusinessConfig
from app.schemas.chat import BrandInfo

router = APIRouter(prefix="/api/brand", tags=["marca"])


@router.get("")
async def read_brand(sessions: SessionsDep, settings: SettingsDep) -> BrandInfo:
    """A cara do negócio. Pública: o chat e a tela de login usam antes de qualquer sessão."""
    async with sessions() as session:
        tenant = await tenants.find(session, settings.tenant_slug)
    brand = Brand()
    if tenant is not None and tenant.config:
        brand = BusinessConfig.from_tenant(tenant.name, tenant.config).brand
    return BrandInfo(name=tenant.name if tenant else "Atendimento", **brand.model_dump())
