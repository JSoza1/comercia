"""Orquestador principal de conversaciones entrantes.

Conecta todas las piezas en un flujo lineal y fácil de auditar:
1. Persiste y deduplica los mensajes entrantes del lote (`messages`).
2. Recupera o crea el `Lead` asociado al `chat_id`.
3. Respeta `bot_paused`: si un humano tomó la conversación, el bot no interviene.
4. Invoca al `AgentRunner` con el historial reciente y las tools contextualizadas.
5. Persiste la respuesta saliente y la entrega al cliente por el canal activo (WAHA).
"""

import logging

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.agent.runner import AgentRunner
from app.agent.tools import build_agent_tools
from app.channels.base import MessagingChannel
from app.core.config import Settings
from app.core.exceptions import AgentExecutionError
from app.db.models import MessageRole
from app.db.repositories.leads import LeadRepository
from app.db.repositories.messages import MessageRepository
from app.rag.vectorstore import DualVectorStore
from app.schemas.messaging import IncomingMessage

logger = logging.getLogger(__name__)

FALLBACK_ERROR_REPLY = (
    "Disculpá, en este momento tuve un problema técnico para responderte. "
    "Por favor intentá de nuevo en unos minutos."
)


class ConversationService:
    """Procesa lotes de mensajes agrupados por el debouncer para un mismo chat."""

    def __init__(
        self,
        *,
        settings: Settings,
        session_factory: async_sessionmaker[AsyncSession],
        vector_store: DualVectorStore,
        messaging_channel: MessagingChannel,
        agent_runner: AgentRunner,
    ) -> None:
        self._settings = settings
        self._session_factory = session_factory
        self._vector_store = vector_store
        self._channel = messaging_channel
        self._agent_runner = agent_runner

    async def handle_batch(self, batch: list[IncomingMessage]) -> None:
        """Procesa un lote de mensajes consecutivos pertenecientes al mismo `chat_id`."""
        if not batch:
            return

        chat_id = batch[0].chat_id
        channel_name = batch[0].channel
        # Tomamos el primer nombre visible disponible en el lote para inicializar el lead
        sender_name = next((m.sender_name for m in batch if m.sender_name), None)

        # Abrimos una sesión de DB dedicada para todo el procesamiento de este lote
        async with self._session_factory() as session:
            lead_repo = LeadRepository(session)
            msg_repo = MessageRepository(session)

            # 1. Deduplicamos cada mensaje del lote usando su ID externo (ej. WAHA).
            # Si el webhook reintenta el mismo evento, `create` devuelve None y se ignora.
            new_messages: list[IncomingMessage] = []
            for msg in batch:
                saved = await msg_repo.create(
                    chat_id=chat_id,
                    channel=channel_name,
                    external_message_id=msg.external_message_id,
                    role=MessageRole.USER,
                    content=msg.text,
                )
                if saved is not None:
                    new_messages.append(msg)

            if not new_messages:
                logger.info("Lote completamente duplicado ignorado para chat=%s.", chat_id)
                return

            # 2. Aseguramos que exista un registro en `leads` y verificamos `bot_paused`.
            # Si un asesor humano tomó el chat, guardamos el mensaje pero no respondemos.
            lead = await lead_repo.get_or_create(
                chat_id=chat_id,
                channel=channel_name,
                name=sender_name,
            )
            if lead.bot_paused:
                logger.info(
                    "Bot pausado para chat=%s: mensaje guardado en historial sin responder.",
                    chat_id,
                )
                return

            # 3. Feedback visual inmediato en WhatsApp (leído + escribiendo)
            await self._channel.send_seen(chat_id)
            await self._channel.start_typing(chat_id)

            try:
                # 4. Recuperamos los últimos N mensajes de Postgres como memoria del agente
                history = await msg_repo.get_recent_history(
                    chat_id=chat_id,
                    limit=self._settings.conversation_history_limit,
                )

                # Inyectamos `chat_id` por closure para que el LLM no pueda alterarlo
                tools = build_agent_tools(
                    chat_id=chat_id,
                    channel=channel_name,
                    lead_repo=lead_repo,
                    vector_store=self._vector_store,
                    messaging_channel=self._channel,
                    owner_whatsapp_chat_id=self._settings.owner_whatsapp_chat_id,
                    rag_top_k=self._settings.rag_top_k,
                )

                reply_text = await self._agent_runner.run(history=history, tools=tools)
            except AgentExecutionError:
                logger.exception("Fallo del agente al responder a chat=%s.", chat_id)
                reply_text = FALLBACK_ERROR_REPLY
            finally:
                # Siempre apagamos el indicador "escribiendo..." aunque falle el LLM
                await self._channel.stop_typing(chat_id)

            # 5. Guardamos la respuesta del agente y la enviamos por el canal
            await msg_repo.create(
                chat_id=chat_id,
                channel=channel_name,
                role=MessageRole.ASSISTANT,
                content=reply_text,
            )
            await self._channel.send_text(chat_id=chat_id, text=reply_text)
            logger.info("Respuesta enviada correctamente a chat=%s.", chat_id)
