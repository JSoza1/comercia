"""Repositorio para gestión de leads (prospectos comerciales).

Mantiene toda la lógica de lectura/escritura de la tabla `leads` desacoplada
de las tools del agente y de los endpoints HTTP.
"""

from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Lead, LeadStatus, utc_now


class LeadRepository:
    """Operaciones CRUD y de estado comercial sobre la tabla `leads`."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get_by_chat_id(self, chat_id: str) -> Lead | None:
        """Obtiene un lead por su identificador de chat, o None si aún no existe."""
        stmt = select(Lead).where(Lead.chat_id == chat_id)
        result = await self._session.execute(stmt)
        return result.scalar_one_or_none()

    async def get_or_create(
        self,
        chat_id: str,
        channel: str = "waha",
        name: str | None = None,
    ) -> Lead:
        """Recupera el lead existente o crea uno nuevo en estado `new`."""
        lead = await self.get_by_chat_id(chat_id)
        if lead is not None:
            return lead

        lead = Lead(
            chat_id=chat_id,
            channel=channel,
            name=name[:150] if name else None,
            status=LeadStatus.NEW.value,
            extra_data={},
        )
        self._session.add(lead)
        try:
            await self._session.commit()
        except IntegrityError:
            # Si otro request concurrente creó el mismo `chat_id`, recuperamos ese registro
            await self._session.rollback()
            existing = await self.get_by_chat_id(chat_id)
            if existing is not None:
                return existing
            raise
        await self._session.refresh(lead)
        return lead

    async def upsert(
        self,
        chat_id: str,
        *,
        channel: str = "waha",
        name: str | None = None,
        email: str | None = None,
        company: str | None = None,
        interest: str | None = None,
        summary: str | None = None,
        extra_data: dict[str, Any] | None = None,
        status: LeadStatus | None = None,
        bot_paused: bool | None = None,
    ) -> Lead:
        """Crea o actualiza incrementalmente un lead sin pisar campos no enviados.

        En `extra_data` (JSONB) realiza un merge con los datos previos para no
        perder atributos capturados en turnos anteriores de la conversación.
        """
        lead = await self.get_by_chat_id(chat_id)
        if lead is None:
            lead = Lead(
                chat_id=chat_id,
                channel=channel,
                status=status.value if status else LeadStatus.NEW.value,
                extra_data={},
            )
            self._session.add(lead)

        if name is not None:
            lead.name = name[:150]
        if email is not None:
            lead.email = email[:255]
        if company is not None:
            lead.company = company[:150]
        if interest is not None:
            lead.interest = interest[:200]
        if summary is not None:
            lead.summary = summary
        if status is not None:
            lead.status = status.value
        if bot_paused is not None:
            lead.bot_paused = bot_paused
        if extra_data:
            # Creamos un nuevo dict para que SQLAlchemy detecte la mutación del JSONB
            merged = dict(lead.extra_data or {})
            merged.update(extra_data)
            lead.extra_data = merged

        lead.updated_at = utc_now()
        await self._session.commit()
        await self._session.refresh(lead)
        return lead

    async def set_bot_paused(self, chat_id: str, paused: bool) -> Lead | None:
        """Pausa o reactiva las respuestas automáticas del agente para un chat."""
        lead = await self.get_by_chat_id(chat_id)
        if lead is None:
            return None
        lead.bot_paused = paused
        lead.updated_at = utc_now()
        await self._session.commit()
        await self._session.refresh(lead)
        return lead

    async def list_recent(self, limit: int = 50) -> list[Lead]:
        """Lista los leads más recientemente actualizados (para administración)."""
        stmt = select(Lead).order_by(Lead.updated_at.desc()).limit(limit)
        result = await self._session.execute(stmt)
        return list(result.scalars().all())
