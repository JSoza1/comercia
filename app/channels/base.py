"""Contrato genérico (`Protocol`) para cualquier canal de mensajería.

El servicio de conversación y las tools dependen únicamente de este protocolo,
no de WAHA directamente. Así es posible agregar Telegram, Instagram o Webchat
implementando estos mismos métodos sin tocar la lógica comercial.
"""

from typing import Protocol


class MessagingChannel(Protocol):
    """Interfaz mínima que debe implementar cualquier adaptador de canal."""

    async def send_text(self, chat_id: str, text: str) -> None:
        """Envía un mensaje de texto al usuario identificado por `chat_id`."""
        ...

    async def send_seen(self, chat_id: str) -> None:
        """Marca la conversación como leída (opcional según soporte del canal)."""
        ...

    async def start_typing(self, chat_id: str) -> None:
        """Indica al usuario que el agente está redactando una respuesta."""
        ...

    async def stop_typing(self, chat_id: str) -> None:
        """Detiene el indicador de escritura."""
        ...
