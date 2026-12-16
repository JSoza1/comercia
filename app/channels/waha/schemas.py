"""Modelos Pydantic para validar los payloads entrantes de webhooks de WAHA.

WAHA envía distintos campos según el motor configurado (NOWEB, WEBJS, GOWS).
Usamos `extra="ignore"` para tolerar campos adicionales sin romper la validación,
mientras validamos estrictamente los campos que necesita ComercIA.
"""

from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class WahaMessagePayload(BaseModel):
    """Cuerpo del evento `message` enviado por WAHA."""

    model_config = ConfigDict(extra="ignore", populate_by_name=True)

    id: str = Field(
        ...,
        min_length=1,
        max_length=150,
        description="ID único del mensaje en WhatsApp/WAHA.",
    )
    from_chat: str = Field(
        ...,
        min_length=1,
        max_length=120,
        alias="from",
        description="Chat ID del remitente (ej. '5491112345678@c.us').",
    )
    body: str | None = Field(
        default=None,
        description="Texto del mensaje (puede ser None en mensajes solo multimedia).",
    )
    from_me: bool = Field(
        default=False,
        alias="fromMe",
        description="True cuando el mensaje fue enviado por la propia cuenta conectada.",
    )
    has_media: bool = Field(
        default=False,
        alias="hasMedia",
        description="Indica si el mensaje contiene audio, imagen o archivo adjunto.",
    )
    raw_data: dict[str, Any] = Field(
        default_factory=dict,
        alias="_data",
        description="Metadatos crudos opcionales (donde suele venir `notifyName`).",
    )


class WahaWebhookEvent(BaseModel):
    """Envoltorio raíz de los webhooks emitidos por WAHA."""

    model_config = ConfigDict(extra="ignore")

    event: str = Field(..., description="Tipo de evento WAHA (ej. 'message', 'session.status').")
    session: str = Field(default="default", description="Nombre de la sesión WAHA.")
    payload: dict[str, Any] = Field(default_factory=dict)
