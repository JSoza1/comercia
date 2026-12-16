"""Dependencias de FastAPI para inyección de servicios y autenticación."""

import hmac
from collections.abc import AsyncIterator
from typing import cast

from fastapi import Depends, Header, HTTPException, Request, Security, status
from fastapi.security import APIKeyHeader
from langchain_core.language_models.chat_models import BaseChatModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.db.session import DatabaseManager
from app.rag.vectorstore import DualVectorStore
from app.services.debouncer import MessageDebouncer
from app.services.insights import InsightsService

# Define el esquema de seguridad visible en Swagger UI (/docs -> botón "Authorize")
admin_api_key_scheme = APIKeyHeader(name="X-API-Key", auto_error=False)


def verify_admin_api_key(
    api_key: str | None = Security(admin_api_key_scheme),
    settings: Settings = Depends(get_settings),
) -> None:
    """Valida el header `X-API-Key` en tiempo constante para rutas `/admin/*`."""
    expected = settings.admin_api_key.get_secret_value()
    # `hmac.compare_digest` evita ataques de timing al comparar secretos byte a byte
    if not api_key or not hmac.compare_digest(api_key, expected):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="API Key administrativa inválida o ausente.",
        )


def verify_waha_webhook_secret(
    x_webhook_secret: str | None = Header(default=None, alias="X-Webhook-Secret"),
    settings: Settings = Depends(get_settings),
) -> None:
    """Valida el secreto opcional del webhook de WAHA si fue configurado en `.env`."""
    if settings.waha_webhook_secret is None:
        return

    expected = settings.waha_webhook_secret.get_secret_value()
    if not x_webhook_secret or not hmac.compare_digest(x_webhook_secret, expected):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Secreto de webhook inválido.",
        )


def get_db_manager(request: Request) -> DatabaseManager:
    """Recupera el `DatabaseManager` inicializado en el lifespan de FastAPI."""
    return cast(DatabaseManager, request.app.state.db_manager)


async def get_db_session(
    db_manager: DatabaseManager = Depends(get_db_manager),
) -> AsyncIterator[AsyncSession]:
    """Entrega una sesión async de SQLAlchemy por request HTTP."""
    # El `async with` + `yield` garantiza cerrar/devolver la conexión al pool al terminar
    async with db_manager.session_factory() as session:
        yield session


def get_vector_store(request: Request) -> DualVectorStore:
    """Recupera el `DualVectorStore` (`business_knowledge` + `sales_insights`)."""
    return cast(DualVectorStore, request.app.state.vector_store)


def get_debouncer(request: Request) -> MessageDebouncer:
    """Recupera el `MessageDebouncer` compartido para webhooks entrantes."""
    return cast(MessageDebouncer, request.app.state.debouncer)


def get_chat_model(request: Request) -> BaseChatModel:
    """Recupera el modelo LLM compartido (usado también en `/admin/insights/ask`)."""
    return cast(BaseChatModel, request.app.state.chat_model)


def get_insights_service(
    vector_store: DualVectorStore = Depends(get_vector_store),
    chat_model: BaseChatModel = Depends(get_chat_model),
    settings: Settings = Depends(get_settings),
) -> InsightsService:
    """Construye `InsightsService` vía inyección de dependencias de FastAPI."""
    return InsightsService(
        vector_store=vector_store,
        chat_model=chat_model,
        settings=settings,
    )
