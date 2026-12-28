from fastapi import APIRouter, HTTPException, Response, status
from redis.exceptions import RedisError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import SESSION_COOKIE, SESSION_TTL, create_session_token
from app.models import Tenant, User
from app.routers.deps import RedisDep, SecretDep, SessionsDep, SettingsDep, UserDep
from app.schemas.panel import CurrentUser, LoginRequest
from app.services.login import InvalidCredentialsError, TooManyAttemptsError, authenticate

router = APIRouter(prefix="/api/auth", tags=["painel: sessão"])


@router.post("/login")
async def login(
    credentials: LoginRequest,
    response: Response,
    sessions: SessionsDep,
    redis: RedisDep,
    secret: SecretDep,
    settings: SettingsDep,
) -> CurrentUser:
    try:
        async with sessions() as session:
            user = await authenticate(session, redis, credentials.email, credentials.password)
            current = await _describe(session, user)
    except InvalidCredentialsError:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "E-mail ou senha incorretos") from None
    except TooManyAttemptsError as error:
        minutes = -(-error.retry_after // 60)
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            f"Muitas tentativas. Tente de novo em {minutes} min.",
            headers={"Retry-After": str(error.retry_after)},
        ) from None
    except RedisError:
        # Sem o contador não há limite de tentativas: melhor fechar do que abrir
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE, "Login indisponível agora"
        ) from None

    response.set_cookie(
        SESSION_COOKIE,
        create_session_token(user.id, secret),
        max_age=int(SESSION_TTL.total_seconds()),
        path="/api",
        httponly=True,  # o JavaScript da página não consegue ler
        samesite="lax",  # outro site não consegue enviar ações em nome do usuário
        secure=settings.app_env == "production",  # local roda em http
    )
    return current


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(response: Response) -> None:
    response.delete_cookie(SESSION_COOKIE, path="/api")


@router.get("/me")
async def me(user: UserDep, sessions: SessionsDep) -> CurrentUser:
    async with sessions() as session:
        return await _describe(session, user)


async def _describe(session: AsyncSession, user: User) -> CurrentUser:
    tenant = await session.get_one(Tenant, user.tenant_id)
    return CurrentUser(name=user.name, email=user.email, business=tenant.name)
