"""Contratos internos de mensajería desacoplados del canal.

El agente y el orquestador trabajan exclusivamente con estos DTOs y nunca
dependen del formato específico de WAHA. Esto permite agregar otros canales
(Telegram, Instagram, Webchat) sin modificar el núcleo del agente.
"""

from datetime import UTC, datetime

from pydantic import BaseModel, Field


class IncomingMessage(BaseModel):
    """Representa un mensaje normalizado que llega desde cualquier canal."""

    external_message_id: str = Field(
        ...,
        description="ID único provisto por el canal (usado para deduplicación).",
    )
    chat_id: str = Field(
        ...,
        description="Identificador único del chat/usuario en el canal.",
    )
    channel: str = Field(
        default="waha",
        description="Nombre del canal de origen (ej. 'waha', 'telegram', 'web').",
    )
    text: str = Field(
        ...,
        min_length=1,
        description="Contenido textual limpio del mensaje.",
    )
    sender_name: str | None = Field(
        default=None,
        description="Nombre visible del contacto en el canal, si está disponible.",
    )
    received_at: datetime = Field(
        default_factory=lambda: datetime.now(UTC),
        description="Marca temporal UTC de recepción.",
    )
