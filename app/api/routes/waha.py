"""Endpoint receptor de webhooks de WAHA (`POST /webhooks/waha`).

Regla clave de arquitectura para webhooks:
Responder `200 OK` lo más rápido posible para que WAHA no reintente ni marque
timeout, delegando el agrupamiento y la respuesta del LLM al `MessageDebouncer`.
"""

import logging

from fastapi import APIRouter, Depends

from app.api.deps import get_debouncer, verify_waha_webhook_secret
from app.channels.waha.adapter import parse_waha_event
from app.channels.waha.schemas import WahaWebhookEvent
from app.core.config import Settings, get_settings
from app.services.debouncer import MessageDebouncer

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/webhooks", tags=["Webhooks"])


@router.post(
    "/waha",
    summary="Recibir eventos de WhatsApp desde WAHA",
    dependencies=[Depends(verify_waha_webhook_secret)],
)
async def receive_waha_webhook(
    event: WahaWebhookEvent,
    debouncer: MessageDebouncer = Depends(get_debouncer),
    settings: Settings = Depends(get_settings),
) -> dict[str, str]:
    """Valida, filtra y encola mensajes entrantes de WAHA en el debouncer."""
    # Ignoramos eventos de otras sesiones si un mismo contenedor WAHA atiende varios bots
    if event.session != settings.waha_session:
        logger.debug(
            "Evento WAHA ignorado por sesión distinta: recibida='%s' esperada='%s'.",
            event.session,
            settings.waha_session,
        )
        return {"status": "ignored"}

    # Traducimos el payload de WAHA al DTO interno; devuelve None si es grupo, propio o vacío
    incoming = parse_waha_event(event)
    if incoming is None:
        return {"status": "ignored"}

    logger.info(
        "Mensaje encolado desde WAHA: chat=%s external_id=%s",
        incoming.chat_id,
        incoming.external_message_id,
    )
    # Encolamos en segundo plano y respondemos 200 OK al instante para evitar timeouts de WAHA
    await debouncer.enqueue(incoming)
    return {"status": "accepted"}
