"""Configuración tipada de la aplicación mediante pydantic-settings.

Centraliza todas las variables de entorno en un único objeto validado al inicio.
Si falta una variable crítica o tiene un tipo inválido, la app falla rápido al
arrancar en lugar de explotar en mitad de una conversación con un cliente.
"""

from functools import lru_cache
from typing import Literal, Self

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Configuración global cargada desde variables de entorno o archivo `.env`."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # --- Aplicación ---
    app_env: Literal["development", "staging", "production"] = "development"
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    enable_docs: bool = True

    # --- Identidad del negocio (parametrizable para replicar en cualquier rubro) ---
    business_name: str = "Tu Negocio"
    business_language: str = "es-AR"
    business_tone: str = "cercano, profesional, claro y conciso"

    # --- Seguridad ---
    admin_api_key: SecretStr = Field(
        default=SecretStr("dev-admin-key"),
        description="Clave requerida en el header X-API-Key para endpoints /admin/*.",
    )
    waha_webhook_secret: SecretStr | None = Field(
        default=None,
        description="Secreto opcional validado contra el header X-Webhook-Secret.",
    )

    # --- PostgreSQL + pgvector ---
    database_url: str = Field(
        default="postgresql+psycopg://comercia:comercia_password@localhost:5432/comercia",
        description="Cadena de conexión SQLAlchemy + psycopg3.",
    )

    # --- NVIDIA NIM (LLM + Embeddings) ---
    nvidia_api_key: SecretStr = Field(
        default=SecretStr(""),
        description="API key de NVIDIA NIM (https://build.nvidia.com/).",
    )
    nvidia_chat_model: str = "meta/llama-3.1-70b-instruct"
    nvidia_embedding_model: str = "nvidia/nemotron-3.5-embed-1b"
    llm_temperature: float = Field(default=0.2, ge=0.0, le=1.0)

    # --- WAHA (WhatsApp HTTP API) ---
    waha_base_url: str = "http://localhost:3000"
    waha_api_key: SecretStr = Field(
        default=SecretStr(""),
        description="API key configurada en el contenedor de WAHA.",
    )
    waha_session: str = "default"
    owner_whatsapp_chat_id: str | None = Field(
        default=None,
        description="Chat ID del equipo comercial/dueño para recibir alertas de handoff.",
    )

    # --- Comportamiento conversacional y RAG ---
    debounce_seconds: float = Field(default=4.0, ge=0.0, le=30.0)
    debounce_max_wait_seconds: float = Field(default=15.0, ge=1.0, le=60.0)
    conversation_history_limit: int = Field(default=12, ge=1, le=50)
    agent_max_tool_iterations: int = Field(default=5, ge=1, le=10)
    rag_top_k: int = Field(default=4, ge=1, le=20)

    # --- Nombres de colecciones vectoriales en langchain-postgres ---
    knowledge_collection_name: str = "business_knowledge"
    insights_collection_name: str = "sales_insights"

    @field_validator("waha_base_url")
    @classmethod
    def normalize_waha_url(cls, value: str) -> str:
        """Elimina barras finales para evitar URLs duplicadas al concatenar rutas."""
        return value.rstrip("/")

    @field_validator("owner_whatsapp_chat_id", "waha_webhook_secret", mode="before")
    @classmethod
    def empty_str_to_none(cls, value: object) -> object:
        """Convierte strings vacíos en None para variables opcionales de `.env`."""
        if isinstance(value, str) and not value.strip():
            return None
        return value

    @model_validator(mode="after")
    def validate_production_secrets(self) -> Self:
        """Impide arrancar en producción con claves por defecto o demasiado cortas."""
        if self.app_env == "production":
            admin_key = self.admin_api_key.get_secret_value().strip()
            weak_admin = {"", "dev-admin-key", "cambia-esta-clave-admin-super-secreta"}
            if admin_key in weak_admin or len(admin_key) < 16:
                raise ValueError(
                    "En producción (APP_ENV=production) debés configurar un ADMIN_API_KEY "
                    "seguro de al menos 16 caracteres."
                )

            webhook_secret = (
                self.waha_webhook_secret.get_secret_value().strip()
                if self.waha_webhook_secret is not None
                else ""
            )
            weak_webhook = {"", "cambia-este-secreto-webhook"}
            if webhook_secret in weak_webhook or len(webhook_secret) < 12:
                raise ValueError(
                    "En producción (APP_ENV=production) debés configurar un "
                    "WAHA_WEBHOOK_SECRET seguro de al menos 12 caracteres."
                )

            nvidia_key = self.nvidia_api_key.get_secret_value().strip()
            if not nvidia_key or nvidia_key == "nvapi-REEMPLAZAR-CON-TU-KEY":
                raise ValueError(
                    "En producción (APP_ENV=production) debés configurar un NVIDIA_API_KEY válido."
                )

            waha_key = self.waha_api_key.get_secret_value().strip()
            if waha_key in {"", "cambia-esta-api-key-waha"}:
                raise ValueError(
                    "En producción (APP_ENV=production) debés configurar un WAHA_API_KEY válido."
                )

            if "comercia_password" in self.database_url:
                raise ValueError(
                    "En producción (APP_ENV=production) cambiá la contraseña por defecto "
                    "de DATABASE_URL."
                )
        return self


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Devuelve una instancia cacheada de Settings (singleton de configuración)."""
    return Settings()
