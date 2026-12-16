"""Gestión del engine asíncrono de SQLAlchemy e inicialización del esquema.

Este proyecto prescinde intencionalmente de Alembic para mantener una huella
mínima de dependencias: las tablas propias se crean de forma idempotente al
arrancar la aplicación (`create_all`) junto con la extensión `pgvector`.
"""

import logging

from sqlalchemy import text
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.db.models import Base

logger = logging.getLogger(__name__)


class DatabaseManager:
    """Encapsula el ciclo de vida del engine async y la fábrica de sesiones."""

    def __init__(self, database_url: str) -> None:
        self.database_url = database_url
        self.engine: AsyncEngine = create_async_engine(
            database_url,
            # Verifica que la conexión siga viva antes de usarla (evita errores tras reinicios)
            pool_pre_ping=True,
            pool_size=5,
            max_overflow=10,
        )
        self.session_factory: async_sessionmaker[AsyncSession] = async_sessionmaker(
            bind=self.engine,
            class_=AsyncSession,
            # Evita que los objetos ORM caduquen después de hacer commit
            expire_on_commit=False,
            autoflush=False,
        )

    async def initialize(self) -> None:
        """Habilita `pgvector` (en Postgres) y crea las tablas si aún no existen."""
        async with self.engine.begin() as conn:
            if conn.dialect.name == "postgresql":
                # Requisito previo para que langchain-postgres cree columnas tipo vector
                await conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
            await conn.run_sync(Base.metadata.create_all)
        logger.info("Base de datos inicializada correctamente (pgvector + tablas ORM).")

    async def healthcheck(self) -> bool:
        """Verifica conectividad real contra la base de datos (usado en /ready)."""
        try:
            async with self.engine.connect() as conn:
                await conn.execute(text("SELECT 1"))
            return True
        except Exception:
            logger.exception("Fallo en healthcheck de base de datos.")
            return False

    async def close(self) -> None:
        """Cierra ordenadamente el pool de conexiones al apagar la aplicación."""
        await self.engine.dispose()
        logger.info("Pool de conexiones de base de datos cerrado.")
