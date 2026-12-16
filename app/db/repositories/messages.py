"""Repositorio para historial conversacional y deduplicación de mensajes."""

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Message, MessageRole


class MessageRepository:
    """Gestiona la persistencia y recuperación ordenada de mensajes por chat."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def create(
        self,
        *,
        chat_id: str,
        role: MessageRole,
        content: str,
        channel: str = "waha",
        external_message_id: str | None = None,
    ) -> Message | None:
        """Persiste un mensaje; devuelve None si `external_message_id` está duplicado."""
        message = Message(
            chat_id=chat_id,
            channel=channel,
            external_message_id=external_message_id,
            role=role.value,
            content=content,
        )
        self._session.add(message)
        try:
            await self._session.commit()
        except IntegrityError:
            # Protección frente a condiciones de carrera si WAHA reenvía el mismo webhook
            await self._session.rollback()
            return None
        await self._session.refresh(message)
        return message

    async def get_recent_history(self, chat_id: str, limit: int = 12) -> list[Message]:
        """Recupera los últimos N mensajes de un chat en orden cronológico ascendente."""
        # Pedimos los más recientes en orden descendente para aplicar LIMIT en SQL,
        # y luego invertimos la lista en Python para entregársela ordenada al LLM.
        stmt = (
            select(Message)
            .where(Message.chat_id == chat_id)
            .order_by(Message.created_at.desc(), Message.id.desc())
            .limit(limit)
        )
        result = await self._session.execute(stmt)
        messages = list(result.scalars().all())
        messages.reverse()
        return messages
