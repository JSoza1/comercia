"""Punto de entrada principal de la aplicación FastAPI (`comercia`).

Administra el ciclo de vida (`lifespan`) de todos los recursos compartidos:
- Pool de conexiones async a PostgreSQL + creación inicial de tablas y `pgvector`.
- Modelos de NVIDIA NIM (chat + embeddings) y doble colección `DualVectorStore`.
- Cliente HTTP async de WAHA (`WahaClient`).
- Orquestador `ConversationService` y `MessageDebouncer`.
"""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.agent.llm import create_chat_model, create_embeddings_model
from app.agent.prompts import build_sales_system_prompt
from app.agent.runner import AgentRunner
from app.api.router import api_router
from app.channels.waha.client import WahaClient
from app.core.config import Settings, get_settings
from app.core.logging import setup_logging
from app.db.session import DatabaseManager
from app.rag.vectorstore import DualVectorStore
from app.services.conversation import ConversationService
from app.services.debouncer import MessageDebouncer

logger = logging.getLogger(__name__)


def create_app(settings: Settings | None = None) -> FastAPI:
    """Factory de la app FastAPI (facilita inyectar configuraciones en tests)."""
    app_settings = settings or get_settings()
    setup_logging(app_settings.log_level)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        # Todo lo que está antes del `yield` corre UNA sola vez al arrancar el servidor.
        logger.info(
            "Iniciando ComercIA para '%s' (env=%s)...",
            app_settings.business_name,
            app_settings.app_env,
        )

        # 1. Inicializamos el pool de Postgres, activamos `pgvector` y creamos tablas ORM
        db_manager = DatabaseManager(app_settings.database_url)
        await db_manager.initialize()

        # 2. Instanciamos LLM + Embeddings de NVIDIA NIM y preparamos las 2 colecciones
        chat_model = create_chat_model(app_settings)
        embeddings_model = create_embeddings_model(app_settings)
        vector_store = DualVectorStore(
            engine=db_manager.engine,
            embeddings=embeddings_model,
            knowledge_collection=app_settings.knowledge_collection_name,
            insights_collection=app_settings.insights_collection_name,
        )
        await vector_store.initialize()

        # 3. Conectamos cliente HTTP async de WAHA, el ejecutor del agente y el debouncer
        waha_client = WahaClient(
            base_url=app_settings.waha_base_url,
            api_key=app_settings.waha_api_key.get_secret_value(),
            session=app_settings.waha_session,
        )
        agent_runner = AgentRunner(
            chat_model=chat_model,
            system_prompt=build_sales_system_prompt(app_settings),
            max_tool_iterations=app_settings.agent_max_tool_iterations,
        )
        conversation_service = ConversationService(
            settings=app_settings,
            session_factory=db_manager.session_factory,
            vector_store=vector_store,
            messaging_channel=waha_client,
            agent_runner=agent_runner,
        )
        debouncer = MessageDebouncer(
            handler=conversation_service.handle_batch,
            debounce_seconds=app_settings.debounce_seconds,
            max_wait_seconds=app_settings.debounce_max_wait_seconds,
        )

        # Guardamos los singletons en `app.state` para inyectarlos en los endpoints
        app.state.db_manager = db_manager
        app.state.chat_model = chat_model
        app.state.vector_store = vector_store
        app.state.waha_client = waha_client
        app.state.debouncer = debouncer

        try:
            # Mientras la app está viva aceptando requests, la ejecución pausa aquí
            yield
        finally:
            # Al apagar el contenedor (SIGTERM/Ctrl+C), liberamos conexiones en orden
            logger.info("Apagando ComercIA y liberando recursos...")
            await debouncer.shutdown()
            await waha_client.close()
            await db_manager.close()

    app = FastAPI(
        title="ComercIA — Agente Vendedor IA Multicanal",
        description=(
            "API de ComercIA: agente vendedor consultivo multicanal (WhatsApp vía WAHA "
            "como canal principal, extensible a otros canales) con FastAPI, LangChain, "
            "NVIDIA NIM y PostgreSQL + pgvector."
        ),
        version="0.1.0",
        docs_url="/docs" if app_settings.enable_docs else None,
        redoc_url="/redoc" if app_settings.enable_docs else None,
        lifespan=lifespan,
    )
    app.include_router(api_router)
    return app


app = create_app()
