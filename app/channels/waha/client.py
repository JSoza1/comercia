"""Cliente HTTP asíncrono (`httpx`) para comunicarse con WAHA.

Implementa el protocolo `MessagingChannel`. Utiliza un único `httpx.AsyncClient`
con pool de conexiones reutilizable y timeouts estrictos para nunca bloquear el
event loop de FastAPI.
"""

import logging

import httpx

from app.core.exceptions import ChannelDeliveryError

logger = logging.getLogger(__name__)


class WahaClient:
    """Cliente async para la API REST de WAHA (WhatsApp HTTP API)."""

    def __init__(
        self,
        *,
        base_url: str,
        api_key: str,
        session: str = "default",
        timeout_seconds: float = 15.0,
    ) -> None:
        self._session = session
        headers: dict[str, str] = {"Content-Type": "application/json"}
        if api_key:
            headers["X-Api-Key"] = api_key

        self._client = httpx.AsyncClient(
            base_url=base_url.rstrip("/"),
            headers=headers,
            timeout=httpx.Timeout(timeout_seconds),
        )

    async def send_text(self, chat_id: str, text: str) -> None:
        """Envía un mensaje de texto a un chat de WhatsApp vía WAHA."""
        payload = {
            "session": self._session,
            "chatId": chat_id,
            "text": text,
        }
        try:
            response = await self._client.post("/api/sendText", json=payload)
            response.raise_for_status()
        except httpx.HTTPError as exc:
            logger.error("Error enviando texto por WAHA a chat=%s: %s", chat_id, exc)
            raise ChannelDeliveryError(f"Error al enviar mensaje por WAHA: {exc}") from exc

    async def send_seen(self, chat_id: str) -> None:
        """Marca el chat como leído (best-effort: nunca interrumpe el flujo principal)."""
        await self._post_best_effort(
            "/api/sendSeen",
            {"session": self._session, "chatId": chat_id},
        )

    async def start_typing(self, chat_id: str) -> None:
        """Muestra el indicador 'escribiendo...' en WhatsApp (best-effort)."""
        await self._post_best_effort(
            "/api/startTyping",
            {"session": self._session, "chatId": chat_id},
        )

    async def stop_typing(self, chat_id: str) -> None:
        """Oculta el indicador 'escribiendo...' en WhatsApp (best-effort)."""
        await self._post_best_effort(
            "/api/stopTyping",
            {"session": self._session, "chatId": chat_id},
        )

    async def _post_best_effort(self, endpoint: str, payload: dict[str, str]) -> None:
        """Ejecuta acciones cosméticas de UX sin fallar si WAHA no soporta el endpoint."""
        try:
            await self._client.post(endpoint, json=payload)
        except httpx.HTTPError as exc:
            logger.debug("Acción best-effort WAHA %s falló: %s", endpoint, exc)

    async def close(self) -> None:
        """Cierra el pool de conexiones HTTP al apagar la aplicación."""
        await self._client.aclose()
