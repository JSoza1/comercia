"""Endpoints administrativos para consultar y depurar `sales_insights`.

Permite al dueño/administrador:
1. Listar los insights detectados por el agente (`GET /admin/insights`).
2. Borrar insights resueltos u obsoletos (`DELETE /admin/insights/{insight_id}`).
3. Hacer preguntas en lenguaje natural sobre tendencias, objeciones o dudas sin
   respuesta (`POST /admin/insights/ask`), usando RAG sobre `sales_insights`.
"""

import logging

from fastapi import APIRouter, Depends, HTTPException, Path, Query, status
from pydantic import BaseModel, Field

from app.api.deps import get_insights_service, get_vector_store, verify_admin_api_key
from app.core.exceptions import AgentExecutionError, VectorStoreError
from app.rag.vectorstore import DualVectorStore, InsightCategory, StoredVectorRecord
from app.services.insights import InsightsAnalysisResult, InsightsService

logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/admin/insights",
    tags=["Admin - Sales Insights"],
    dependencies=[Depends(verify_admin_api_key)],
)


class AskInsightsRequest(BaseModel):
    """Pregunta analítica del administrador sobre la colección `sales_insights`."""

    question: str = Field(
        ...,
        min_length=5,
        description="Ej. '¿Cuáles son las objeciones más frecuentes de los clientes?'",
    )
    category: InsightCategory | None = Field(
        default=None,
        description="Filtro opcional por categoría de insight.",
    )
    top_k: int = Field(default=10, ge=1, le=30)


@router.get("", response_model=list[StoredVectorRecord], summary="Listar insights capturados")
async def list_insights(
    category: InsightCategory | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    vector_store: DualVectorStore = Depends(get_vector_store),
) -> list[StoredVectorRecord]:
    """Lista los insights guardados en `sales_insights`, opcionalmente por categoría."""
    try:
        return await vector_store.list_insights(
            limit=limit,
            category=category.value if category else None,
        )
    except VectorStoreError as exc:
        logger.exception("Error listando sales_insights.")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Error interno al consultar los insights comerciales.",
        ) from exc


@router.delete(
    "/{insight_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Eliminar un insight obsoleto o ya resuelto",
)
async def delete_insight(
    insight_id: str = Path(
        ...,
        min_length=2,
        max_length=100,
        pattern=r"^[a-zA-Z0-9_-]+$",
        description="Identificador del insight a eliminar.",
    ),
    vector_store: DualVectorStore = Depends(get_vector_store),
) -> None:
    """Elimina un registro puntual de `sales_insights` para mantener la base limpia."""
    try:
        await vector_store.delete_insight(insight_id)
    except VectorStoreError as exc:
        logger.exception("Error eliminando insight '%s'.", insight_id)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Error interno al eliminar el insight.",
        ) from exc


@router.post(
    "/ask",
    response_model=InsightsAnalysisResult,
    summary="Consultar en lenguaje natural sobre objeciones, dudas y tendencias",
)
async def ask_insights(
    body: AskInsightsRequest,
    service: InsightsService = Depends(get_insights_service),
) -> InsightsAnalysisResult:
    """Delega el análisis RAG de `sales_insights` al servicio `InsightsService`."""
    try:
        return await service.ask(
            question=body.question,
            category=body.category.value if body.category else None,
            top_k=body.top_k,
        )
    except (VectorStoreError, AgentExecutionError) as exc:
        logger.exception("Error ejecutando análisis en /admin/insights/ask.")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Error interno al analizar los insights comerciales.",
        ) from exc
