"""Endpoints administrativos para consultar leads y pausar/reactivar el bot."""

from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Path, Query, status
from pydantic import BaseModel, ConfigDict
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_db_session, verify_admin_api_key
from app.db.repositories.leads import LeadRepository

router = APIRouter(
    prefix="/admin/leads",
    tags=["Admin - Leads"],
    dependencies=[Depends(verify_admin_api_key)],
)


class LeadResponse(BaseModel):
    """Representación serializada de un lead del CRM en PostgreSQL."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    chat_id: str
    channel: str
    name: str | None
    email: str | None
    company: str | None
    interest: str | None
    summary: str | None
    extra_data: dict[str, Any]
    status: str
    bot_paused: bool
    created_at: datetime
    updated_at: datetime


class TogglePauseRequest(BaseModel):
    """Payload para pausar o reactivar respuestas automáticas en un chat."""

    paused: bool


@router.get("", response_model=list[LeadResponse], summary="Listar leads recientes")
async def list_leads(
    limit: int = Query(default=50, ge=1, le=200),
    session: AsyncSession = Depends(get_db_session),
) -> list[LeadResponse]:
    """Devuelve los leads más recientemente actualizados."""
    repo = LeadRepository(session)
    leads = await repo.list_recent(limit=limit)
    return [LeadResponse.model_validate(lead) for lead in leads]


@router.patch(
    "/{chat_id}/pause",
    response_model=LeadResponse,
    summary="Pausar o reactivar el bot para un chat específico",
)
async def toggle_bot_pause(
    body: TogglePauseRequest,
    chat_id: str = Path(
        ...,
        min_length=3,
        max_length=120,
        pattern=r"^[a-zA-Z0-9_@.-]+$",
        description="Identificador del chat en el canal.",
    ),
    session: AsyncSession = Depends(get_db_session),
) -> LeadResponse:
    """Permite reactivar el bot luego de un handoff humano o pausarlo manualmente."""
    repo = LeadRepository(session)
    lead = await repo.set_bot_paused(chat_id=chat_id, paused=body.paused)
    if lead is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"No se encontró ningún lead con chat_id='{chat_id}'.",
        )
    return LeadResponse.model_validate(lead)
