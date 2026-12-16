"""Buffer / Debouncer de mensajes entrantes por `chat_id`.

En WhatsApp es muy habitual que los usuarios envíen una misma idea partida en
varios mensajes consecutivos ("Hola", "quería consultar", "por una web").

Cómo funciona:
- Cada mensaje nuevo de un `chat_id` se acumula en el buffer y REINICIA un timer
  de `debounce_seconds` (ej. 4s).
- Para evitar esperas infinitas con usuarios que escriben sin parar, se aplica
  un tope `max_wait_seconds` (ej. 15s) contado desde el primer mensaje del lote.
- Al vencer cualquiera de los dos plazos, se despacha el lote completo unido al
  callback de procesamiento, generando una sola respuesta coherente y ahorrando
  llamadas al LLM.

Nota de arquitectura: esta implementación vive en memoria (`asyncio`) y asume
1 worker de `uvicorn`. Al estar encapsulada en esta clase, si en el futuro se
escala a múltiples réplicas, basta reemplazarla por una versión sobre Redis sin
modificar el webhook ni el agente.
"""

import asyncio
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from time import monotonic

from app.schemas.messaging import IncomingMessage

logger = logging.getLogger(__name__)

BatchHandler = Callable[[list[IncomingMessage]], Awaitable[None]]


@dataclass
class _ChatBuffer:
    """Estado temporal de mensajes pendientes para un chat específico."""

    messages: list[IncomingMessage] = field(default_factory=list)
    first_received_monotonic: float = field(default_factory=monotonic)
    timer_task: asyncio.Task[None] | None = None


class MessageDebouncer:
    """Agrupa mensajes rápidos consecutivos del mismo `chat_id` antes de procesarlos."""

    def __init__(
        self,
        *,
        handler: BatchHandler,
        debounce_seconds: float = 4.0,
        max_wait_seconds: float = 15.0,
        max_messages_per_batch: int = 20,
    ) -> None:
        self._handler = handler
        self._debounce_seconds = debounce_seconds
        self._max_wait_seconds = max_wait_seconds
        self._max_messages_per_batch = max_messages_per_batch
        self._buffers: dict[str, _ChatBuffer] = {}

    async def enqueue(self, message: IncomingMessage) -> None:
        """Agrega un mensaje al buffer del chat y reprograma el timer de despacho."""
        chat_id = message.chat_id
        # Usamos reloj monotónico (no reloj de pared) para medir intervalos sin saltos NTP
        now = monotonic()
        buffer = self._buffers.get(chat_id)

        if buffer is None:
            # Primer mensaje del lote: creamos el buffer y registramos cuándo empezó
            buffer = _ChatBuffer(messages=[message], first_received_monotonic=now)
            self._buffers[chat_id] = buffer
        else:
            # Acotamos la cantidad de mensajes por lote para proteger memoria ante floods
            if len(buffer.messages) < self._max_messages_per_batch:
                buffer.messages.append(message)
            else:
                logger.warning(
                    "Límite de %d mensajes por lote alcanzado para chat=%s; mensaje descartado.",
                    self._max_messages_per_batch,
                    chat_id,
                )
            if buffer.timer_task is not None and not buffer.timer_task.done():
                buffer.timer_task.cancel()

        # Calculamos la espera sin superar nunca `max_wait_seconds` desde el 1er mensaje
        elapsed = now - buffer.first_received_monotonic
        remaining_max = max(0.0, self._max_wait_seconds - elapsed)
        delay = min(self._debounce_seconds, remaining_max)

        # Creamos una tarea async en segundo plano para esperar y despachar el lote
        buffer.timer_task = asyncio.create_task(
            self._flush_after(chat_id, delay),
            name=f"debounce-{chat_id}",
        )

    async def _flush_after(self, chat_id: str, delay: float) -> None:
        """Espera `delay` segundos y despacha el lote acumulado al handler."""
        try:
            if delay > 0:
                await asyncio.sleep(delay)
        except asyncio.CancelledError:
            # Cancelación esperada cuando llega otro mensaje antes de vencer el timer
            return

        buffer = self._buffers.pop(chat_id, None)
        if buffer is None or not buffer.messages:
            return

        try:
            await self._handler(buffer.messages)
        except Exception:
            logger.exception("Error procesando lote de mensajes para chat=%s.", chat_id)

    async def shutdown(self) -> None:
        """Cancela timers pendientes de forma ordenada al apagar FastAPI."""
        tasks = [
            buf.timer_task
            for buf in self._buffers.values()
            if buf.timer_task is not None and not buf.timer_task.done()
        ]
        self._buffers.clear()
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
