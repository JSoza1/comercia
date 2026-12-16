"""Adaptador que traduce eventos de WAHA al DTO interno `IncomingMessage`.

Centraliza las reglas de filtrado propias de WhatsApp:
- Solo procesa eventos `message`.
- Ignora mensajes enviados por la propia cuenta (`fromMe=True`) para evitar loops.
- Ignora chats grupales (`@g.us`) y estados/difusión (`@broadcast`).
- Descarta mensajes vacíos (ej. stickers o audios sin texto, listos para extender).
"""

import logging

from pydantic import ValidationError

from app.channels.waha.schemas import WahaMessagePayload, WahaWebhookEvent
from app.schemas.messaging import IncomingMessage

logger = logging.getLogger(__name__)

# Tope de longitud por mensaje entrante para evitar abuso de memoria y tokens LLM
MAX_INCOMING_TEXT_LENGTH = 4000


def parse_waha_event(event: WahaWebhookEvent) -> IncomingMessage | None:
    """Convierte un evento WAHA en `IncomingMessage` o devuelve None si debe ignorarse."""
    if event.event != "message":
        return None

    try:
        payload = WahaMessagePayload.model_validate(event.payload)
    except ValidationError as exc:
        logger.warning("Payload de evento 'message' de WAHA inválido: %s", exc)
        return None

    if payload.from_me:
        # Evita que el bot se responda a sí mismo o a respuestas manuales del dueño
        return None

    chat_id = payload.from_chat.strip()
    if not chat_id or chat_id.endswith("@g.us") or chat_id.endswith("@broadcast"):
        # Por diseño, el vendedor solo atiende conversaciones privadas 1 a 1
        return None

    text = (payload.body or "").strip()
    if not text:
        logger.info(
            "Mensaje sin texto ignorado (has_media=%s) en chat=%s.",
            payload.has_media,
            chat_id,
        )
        return None
    if len(text) > MAX_INCOMING_TEXT_LENGTH:
        logger.warning(
            "Mensaje truncado por exceder %d caracteres en chat=%s.",
            MAX_INCOMING_TEXT_LENGTH,
            chat_id,
        )
        text = text[:MAX_INCOMING_TEXT_LENGTH]

    # Extraemos el nombre visible del contacto si WAHA lo incluye en `_data`
    notify_name = payload.raw_data.get("notifyName")
    sender_name = str(notify_name).strip() if isinstance(notify_name, str) and notify_name else None

    return IncomingMessage(
        external_message_id=payload.id,
        chat_id=chat_id,
        channel="waha",
        text=text,
        sender_name=sender_name,
    )
