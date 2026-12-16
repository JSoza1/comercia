"""Fábrica de modelos LLM y Embeddings usando NVIDIA NIM.

Centraliza la instanciación de `ChatNVIDIA` y `NVIDIAEmbeddings` para que el
resto de la aplicación trabaje contra las interfaces abstractas de
`langchain-core` (`BaseChatModel` y `Embeddings`), facilitando mocks en tests
o un eventual cambio de proveedor sin tocar el agente.
"""

from langchain_core.embeddings import Embeddings
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_nvidia_ai_endpoints import ChatNVIDIA, NVIDIAEmbeddings

from app.core.config import Settings


def create_chat_model(settings: Settings) -> BaseChatModel:
    """Crea el modelo de chat NVIDIA NIM configurado desde `.env`."""
    return ChatNVIDIA(
        model=settings.nvidia_chat_model,
        api_key=settings.nvidia_api_key.get_secret_value(),
        temperature=settings.llm_temperature,
    )


def create_embeddings_model(settings: Settings) -> Embeddings:
    """Crea el modelo de embeddings NVIDIA NIM para `pgvector`.

    `truncate="END"` evita errores si un documento supera la ventana de tokens
    del modelo de embeddings.
    """
    return NVIDIAEmbeddings(
        model=settings.nvidia_embedding_model,
        api_key=settings.nvidia_api_key.get_secret_value(),
        truncate="END",
    )
