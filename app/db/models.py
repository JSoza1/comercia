"""Modelos ORM genéricos y tipados para PostgreSQL.

Diseño intencionalmente agnóstico al rubro del negocio:
- `Lead`: almacena datos comerciales universales + `extra_data` (JSONB) para
  atributos específicos de cada industria sin necesidad de alterar el esquema.
- `Message`: persiste el historial conversacional y garantiza idempotencia ante
  reintentos de webhooks mediante `external_message_id` único.

Nota: las tablas vectoriales (`langchain_pg_collection` y `langchain_pg_embedding`)
son creadas y gestionadas automáticamente por `langchain-postgres`.
"""

from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

from sqlalchemy import JSON, BigInteger, Boolean, DateTime, Index, String, Text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


def utc_now() -> datetime:
    """Devuelve la fecha/hora actual en UTC con timezone explícito."""
    return datetime.now(UTC)


class LeadStatus(StrEnum):
    """Ciclo de vida comercial universal de un prospecto."""

    NEW = "new"
    QUALIFYING = "qualifying"
    QUALIFIED = "qualified"
    HANDED_OFF = "handed_off"
    CLOSED = "closed"


class MessageRole(StrEnum):
    """Rol del emisor dentro del historial conversacional."""

    USER = "user"
    ASSISTANT = "assistant"


class Base(DeclarativeBase):
    """Clase base declarativa para todos los modelos ORM de SQLAlchemy."""


# Usamos JSONB en PostgreSQL (indexable y eficiente) con fallback a JSON estándar
# para permitir tests unitarios sobre SQLite en memoria sin cambiar los modelos.
FlexibleJSON = JSON().with_variant(JSONB(), "postgresql")


class Lead(Base):
    """Prospecto comercial capturado y calificado por el agente."""

    __tablename__ = "leads"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    chat_id: Mapped[str] = mapped_column(String(120), unique=True, nullable=False, index=True)
    channel: Mapped[str] = mapped_column(String(32), nullable=False, default="waha")
    name: Mapped[str | None] = mapped_column(String(150), nullable=True)
    email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    company: Mapped[str | None] = mapped_column(String(150), nullable=True)
    interest: Mapped[str | None] = mapped_column(String(200), nullable=True)
    summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    extra_data: Mapped[dict[str, Any]] = mapped_column(
        FlexibleJSON,
        nullable=False,
        default=dict,
    )
    status: Mapped[str] = mapped_column(
        String(40),
        nullable=False,
        default=LeadStatus.NEW.value,
    )
    bot_paused: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utc_now,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utc_now,
        onupdate=utc_now,
    )


class Message(Base):
    """Mensaje individual del historial de conversación."""

    __tablename__ = "messages"
    __table_args__ = (
        # Índice compuesto para recuperar rápido los últimos N mensajes de un chat
        Index("ix_messages_chat_created", "chat_id", "created_at"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    chat_id: Mapped[str] = mapped_column(String(120), nullable=False, index=True)
    channel: Mapped[str] = mapped_column(String(32), nullable=False, default="waha")
    external_message_id: Mapped[str | None] = mapped_column(
        String(150),
        unique=True,
        nullable=True,
    )
    role: Mapped[str] = mapped_column(String(20), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=utc_now,
    )
