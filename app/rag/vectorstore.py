"""Gestión de la doble colección vectorial en PostgreSQL (`pgvector`).

Arquitectura de doble colección sobre un mismo motor PostgreSQL:
1. `business_knowledge`: conocimiento oficial del negocio (servicios, precios,
   condiciones, FAQs). Es de SOLO LECTURA para el agente vendedor y se gestiona
   exclusivamente vía endpoints administrativos protegidos.
2. `sales_insights`: inteligencia comercial capturada durante conversaciones
   (dudas sin respuesta, objeciones, dolores y señales de compra). Consultable y
   depurable exclusivamente por el administrador.
"""

import logging
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any
from uuid import uuid4

from langchain_core.documents import Document
from langchain_core.embeddings import Embeddings
from langchain_postgres import PGVector
from pydantic import BaseModel, Field
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from app.core.exceptions import VectorStoreError

logger = logging.getLogger(__name__)


class InsightCategory(StrEnum):
    """Categorías válidas de inteligencia comercial en `sales_insights`."""

    KNOWLEDGE_GAP = "knowledge_gap"
    OBJECTION = "objection"
    PAIN_POINT = "pain_point"
    BUYING_SIGNAL = "buying_signal"


class StoredVectorRecord(BaseModel):
    """Representación limpia de un documento guardado en `langchain_pg_embedding`."""

    id: str
    content: str
    metadata: dict[str, Any] = Field(default_factory=dict)


class DualVectorStore:
    """Envuelve dos colecciones `PGVector` sobre la misma base PostgreSQL."""

    def __init__(
        self,
        *,
        engine: AsyncEngine,
        embeddings: Embeddings,
        knowledge_collection: str = "business_knowledge",
        insights_collection: str = "sales_insights",
    ) -> None:
        self._engine = engine
        self._knowledge_collection = knowledge_collection
        self._insights_collection = insights_collection

        # Ambas colecciones reutilizan el mismo pool async de SQLAlchemy
        self._knowledge_store = PGVector(
            embeddings=embeddings,
            collection_name=knowledge_collection,
            connection=engine,
            use_jsonb=True,
            async_mode=True,
        )
        self._insights_store = PGVector(
            embeddings=embeddings,
            collection_name=insights_collection,
            connection=engine,
            use_jsonb=True,
            async_mode=True,
        )

    async def initialize(self) -> None:
        """Crea las tablas internas de `langchain-postgres` si aún no existen."""
        try:
            # Crea `langchain_pg_collection` y `langchain_pg_embedding` una sola vez
            await self._knowledge_store.acreate_tables_if_not_exists()
            # Registra ambas filas lógicas en `langchain_pg_collection`
            await self._knowledge_store.acreate_collection()
            await self._insights_store.acreate_collection()
            logger.info(
                "Colecciones vectoriales listas: '%s' y '%s'.",
                self._knowledge_collection,
                self._insights_collection,
            )
        except Exception as exc:
            raise VectorStoreError(f"No se pudo inicializar pgvector: {exc}") from exc

    # ------------------------------------------------------------------
    # Colección 1: business_knowledge (servicios, precios, FAQs)
    # ------------------------------------------------------------------

    async def upsert_knowledge(
        self,
        *,
        doc_id: str,
        title: str,
        content: str,
        category: str = "general",
        extra_metadata: dict[str, Any] | None = None,
    ) -> StoredVectorRecord:
        """Inserta o reemplaza un documento de negocio de forma idempotente.

        Usar `doc_id` estable (por ejemplo `landing_page` o `faq`) garantiza que
        al actualizar un precio o condición no queden versiones duplicadas.
        """
        metadata: dict[str, Any] = {
            "doc_id": doc_id,
            "title": title,
            "category": category,
            "updated_at": datetime.now(UTC).isoformat(),
        }
        if extra_metadata:
            metadata.update(extra_metadata)

        document = Document(page_content=content.strip(), metadata=metadata)
        try:
            # Eliminamos previamente el mismo ID para asegurar un upsert limpio
            await self._knowledge_store.adelete(ids=[doc_id])
            await self._knowledge_store.aadd_documents(documents=[document], ids=[doc_id])
        except Exception as exc:
            raise VectorStoreError(f"Error al indexar documento '{doc_id}': {exc}") from exc

        return StoredVectorRecord(id=doc_id, content=document.page_content, metadata=metadata)

    async def search_knowledge(self, query: str, k: int = 4) -> list[Document]:
        """Busca los documentos de negocio más relevantes para responder al cliente."""
        try:
            return await self._knowledge_store.asimilarity_search(query=query, k=k)
        except Exception as exc:
            raise VectorStoreError(f"Error al buscar en business_knowledge: {exc}") from exc

    async def delete_knowledge(self, doc_id: str) -> None:
        """Elimina un documento de `business_knowledge` por su ID."""
        try:
            await self._knowledge_store.adelete(ids=[doc_id])
        except Exception as exc:
            raise VectorStoreError(f"Error al eliminar documento '{doc_id}': {exc}") from exc

    async def list_knowledge(self, limit: int = 100) -> list[StoredVectorRecord]:
        """Lista todos los documentos cargados en `business_knowledge`."""
        return await self._list_collection(self._knowledge_collection, limit=limit)

    # ------------------------------------------------------------------
    # Colección 2: sales_insights (objeciones, gaps, dolores, señales)
    # ------------------------------------------------------------------

    async def add_insight(
        self,
        *,
        category: str,
        summary: str,
        chat_id: str | None = None,
    ) -> StoredVectorRecord:
        """Registra un nuevo insight comercial con marca temporal UTC."""
        insight_id = f"insight-{uuid4().hex[:12]}"
        metadata: dict[str, Any] = {
            "category": category,
            "chat_id": chat_id or "unknown",
            "created_at": datetime.now(UTC).isoformat(),
        }
        document = Document(page_content=summary.strip(), metadata=metadata)
        try:
            await self._insights_store.aadd_documents(documents=[document], ids=[insight_id])
        except Exception as exc:
            raise VectorStoreError(f"Error al guardar insight '{insight_id}': {exc}") from exc

        return StoredVectorRecord(id=insight_id, content=document.page_content, metadata=metadata)

    async def search_insights(
        self,
        query: str,
        *,
        k: int = 8,
        category: str | None = None,
    ) -> list[Document]:
        """Busca insights relevantes para consultas analíticas del administrador."""
        filter_dict = {"category": category} if category else None
        try:
            return await self._insights_store.asimilarity_search(
                query=query,
                k=k,
                filter=filter_dict,
            )
        except Exception as exc:
            raise VectorStoreError(f"Error al buscar en sales_insights: {exc}") from exc

    async def delete_insight(self, insight_id: str) -> None:
        """Elimina un insight puntual que ya fue resuelto o dejó de aplicar."""
        try:
            await self._insights_store.adelete(ids=[insight_id])
        except Exception as exc:
            raise VectorStoreError(f"Error al eliminar insight '{insight_id}': {exc}") from exc

    async def list_insights(
        self,
        *,
        limit: int = 100,
        category: str | None = None,
    ) -> list[StoredVectorRecord]:
        """Lista los insights comerciales almacenados, opcionalmente filtrados."""
        return await self._list_collection(
            self._insights_collection,
            limit=limit,
            category=category,
        )

    # ------------------------------------------------------------------
    # Consulta SQL auxiliar para listar colecciones de langchain-postgres
    # ------------------------------------------------------------------

    async def _list_collection(
        self,
        collection_name: str,
        *,
        limit: int = 100,
        category: str | None = None,
    ) -> list[StoredVectorRecord]:
        """Consulta directa y segura sobre `langchain_pg_embedding` por colección."""
        sql = """
            SELECT e.id, e.document, e.cmetadata
            FROM langchain_pg_embedding e
            INNER JOIN langchain_pg_collection c ON c.uuid = e.collection_id
            WHERE c.name = :collection_name
        """
        params: dict[str, Any] = {"collection_name": collection_name, "limit": limit}
        if category:
            sql += " AND e.cmetadata->>'category' = :category"
            params["category"] = category
        sql += " ORDER BY e.id ASC LIMIT :limit"

        try:
            async with self._engine.connect() as conn:
                result = await conn.execute(text(sql), params)
                rows = result.mappings().all()
        except Exception as exc:
            raise VectorStoreError(
                f"Error al listar la colección '{collection_name}': {exc}"
            ) from exc

        return [
            StoredVectorRecord(
                id=str(row["id"]),
                content=str(row["document"] or ""),
                metadata=dict(row["cmetadata"] or {}),
            )
            for row in rows
        ]
