"""Endpoints administrativos para gestionar `business_knowledge` en pgvector.

Permiten cargar, actualizar, listar y borrar servicios, precios o FAQs desde
Swagger UI (`/docs`) o mediante el script CLI `scripts/push_knowledge.py`,
sin subir datos privados del negocio a GitHub ni redesplegar la aplicación.
"""

import logging
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Path, Query, status
from pydantic import BaseModel, Field

from app.api.deps import get_vector_store, verify_admin_api_key
from app.core.exceptions import VectorStoreError
from app.rag.vectorstore import DualVectorStore, StoredVectorRecord

logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/admin/knowledge",
    tags=["Admin - Knowledge Base"],
    dependencies=[Depends(verify_admin_api_key)],
)


class UpsertKnowledgeRequest(BaseModel):
    """Payload para crear o actualizar un documento en `business_knowledge`."""

    doc_id: str = Field(
        ...,
        min_length=2,
        max_length=100,
        pattern=r"^[a-zA-Z0-9_-]+$",
        description="Identificador estable del documento (ej. 'landing_page', 'faq').",
    )
    title: str = Field(..., min_length=2, max_length=200)
    content: str = Field(..., min_length=10, description="Texto completo del servicio o FAQ.")
    category: str = Field(default="services", max_length=60)
    extra_metadata: dict[str, Any] | None = Field(default=None)


@router.get("", response_model=list[StoredVectorRecord], summary="Listar documentos cargados")
async def list_knowledge(
    limit: int = Query(default=100, ge=1, le=500),
    vector_store: DualVectorStore = Depends(get_vector_store),
) -> list[StoredVectorRecord]:
    """Devuelve los documentos actualmente indexados en `business_knowledge`."""
    try:
        return await vector_store.list_knowledge(limit=limit)
    except VectorStoreError as exc:
        logger.exception("Error listando business_knowledge.")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Error interno al consultar la base de conocimiento.",
        ) from exc


@router.post(
    "",
    response_model=StoredVectorRecord,
    status_code=status.HTTP_200_OK,
    summary="Crear o actualizar un documento de negocio (idempotente)",
)
async def upsert_knowledge(
    body: UpsertKnowledgeRequest,
    vector_store: DualVectorStore = Depends(get_vector_store),
) -> StoredVectorRecord:
    """Genera el embedding con NVIDIA y guarda/reemplaza el documento en `pgvector`."""
    try:
        return await vector_store.upsert_knowledge(
            doc_id=body.doc_id,
            title=body.title,
            content=body.content,
            category=body.category,
            extra_metadata=body.extra_metadata,
        )
    except VectorStoreError as exc:
        logger.exception("Error indexando documento '%s' en business_knowledge.", body.doc_id)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Error interno al guardar el documento en la base de conocimiento.",
        ) from exc


@router.delete(
    "/{doc_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Eliminar un documento de `business_knowledge`",
)
async def delete_knowledge(
    doc_id: str = Path(
        ...,
        min_length=2,
        max_length=100,
        pattern=r"^[a-zA-Z0-9_-]+$",
        description="Identificador del documento a eliminar.",
    ),
    vector_store: DualVectorStore = Depends(get_vector_store),
) -> None:
    """Borra un documento de la base vectorial cuando un servicio deja de ofrecerse."""
    try:
        await vector_store.delete_knowledge(doc_id)
    except VectorStoreError as exc:
        logger.exception("Error eliminando documento '%s' de business_knowledge.", doc_id)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Error interno al eliminar el documento.",
        ) from exc
