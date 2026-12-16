"""Excepciones de dominio de ComercIA.

Separar excepciones propias permite distinguir fallas de integraciones externas
(WAHA, NVIDIA, Postgres) de errores de validación o de negocio.
"""


class ComerciaError(Exception):
    """Clase base para todas las excepciones del dominio."""


class ChannelDeliveryError(ComerciaError):
    """Error al enviar un mensaje o evento a través de un canal (ej. WAHA)."""


class VectorStoreError(ComerciaError):
    """Error al indexar, consultar o eliminar documentos en pgvector."""


class AgentExecutionError(ComerciaError):
    """Error durante la invocación del modelo LLM o ejecución de tools."""
