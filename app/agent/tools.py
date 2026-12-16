"""Tools tipadas con Pydantic que el agente puede invocar vía tool calling.

Seguridad por diseño:
El `chat_id` y el `channel` del cliente actual se inyectan por closure al crear
las tools para cada turno, en lugar de pedírselos como argumento al LLM. Así es
imposible que un ataque de prompt injection modifique el lead de otro usuario.
"""

import json
import logging
from typing import Any, Literal

from langchain_core.tools import BaseTool, StructuredTool
from pydantic import BaseModel, Field, field_validator

from app.channels.base import MessagingChannel
from app.db.models import Lead, LeadStatus
from app.db.repositories.leads import LeadRepository
from app.rag.vectorstore import DualVectorStore, InsightCategory

logger = logging.getLogger(__name__)


# ----------------------------------------------------------------------
# Schemas Pydantic de entrada para cada tool (validación estricta)
# ----------------------------------------------------------------------


class SearchKnowledgeInput(BaseModel):
    """Parámetros para buscar información oficial en `business_knowledge`."""

    query: str = Field(
        ...,
        min_length=2,
        max_length=300,
        description="Consulta semántica sobre servicios, precios, procesos o FAQs del negocio.",
    )


class UpsertLeadInput(BaseModel):
    """Parámetros para registrar o actualizar datos del prospecto actual."""

    name: str | None = Field(
        default=None,
        max_length=150,
        description="Nombre del cliente si lo mencionó.",
    )
    email: str | None = Field(
        default=None,
        max_length=255,
        description="Email del cliente si lo compartió.",
    )
    company: str | None = Field(
        default=None,
        max_length=150,
        description="Empresa, emprendimiento o rubro.",
    )
    interest: str | None = Field(
        default=None,
        max_length=200,
        description="Producto o servicio principal por el que consulta.",
    )
    summary: str | None = Field(
        default=None,
        max_length=2000,
        description="Resumen conciso de lo que busca o necesita resolver el cliente.",
    )
    status: Literal["new", "qualifying", "qualified", "closed"] | None = Field(
        default=None,
        description="Estado comercial actualizado del prospecto.",
    )
    extra_data: dict[str, Any] | None = Field(
        default=None,
        description=(
            "Atributos específicos del rubro en formato clave-valor "
            "(ej. {'has_domain': false, 'urgency': 'este mes'})."
        ),
    )

    @field_validator("extra_data")
    @classmethod
    def validate_extra_data_bounds(cls, value: dict[str, Any] | None) -> dict[str, Any] | None:
        """Acota cantidad de claves y tamaño serializado para evitar abuso del JSONB."""
        if value is None:
            return None
        if len(value) > 15:
            raise ValueError("extra_data admite como máximo 15 claves por actualización.")
        if len(json.dumps(value, ensure_ascii=False, default=str)) > 2000:
            raise ValueError("extra_data supera el tamaño máximo permitido (2000 caracteres).")
        return value


class HandoffToHumanInput(BaseModel):
    """Parámetros para derivar la conversación a un asesor humano y pausar el bot."""

    reason: str = Field(
        ...,
        min_length=3,
        max_length=200,
        description=(
            "Motivo de la derivación (ej. 'solicita presupuesto a medida', 'quiere contratar')."
        ),
    )
    summary: str = Field(
        ...,
        min_length=5,
        max_length=1500,
        description="Resumen completo y accionable del caso para el asesor humano.",
    )


class LogSalesInsightInput(BaseModel):
    """Parámetros para registrar un insight comercial en `sales_insights`."""

    category: InsightCategory = Field(
        ...,
        description=(
            "Categoría del insight: 'knowledge_gap' (duda sin respuesta), "
            "'objection' (objeción de precio/tiempo/confianza), "
            "'pain_point' (problema del cliente) o 'buying_signal' (disparador de interés)."
        ),
    )
    summary: str = Field(
        ...,
        min_length=8,
        max_length=500,
        description="Descripción clara y anónima del insight para análisis posterior.",
    )


def _format_handoff_alert(chat_id: str, lead: Lead, reason: str, summary: str) -> str:
    """Construye el texto de alerta enviado al WhatsApp del equipo comercial."""
    alert_lines = [
        "Nuevo lead derivado desde ComercIA",
        f"Chat: {chat_id}",
        f"Nombre: {lead.name or 'No informado'}",
        f"Empresa/Rubro: {lead.company or 'No informado'}",
        f"Interés: {lead.interest or 'No informado'}",
        f"Motivo: {reason}",
        f"Resumen: {summary}",
    ]
    if lead.extra_data:
        alert_lines.append(f"Datos extra: {lead.extra_data}")
    return "\n".join(alert_lines)


# ----------------------------------------------------------------------
# Fábrica de tools contextualizadas al `chat_id` del turno actual
# ----------------------------------------------------------------------


def build_agent_tools(
    *,
    chat_id: str,
    channel: str,
    lead_repo: LeadRepository,
    vector_store: DualVectorStore,
    messaging_channel: MessagingChannel,
    owner_whatsapp_chat_id: str | None,
    rag_top_k: int = 4,
) -> list[BaseTool]:
    """Construye la lista de tools disponibles para el agente en un turno concreto."""
    # Contadores por turno para frenar spam de alertas o envenenamiento de `sales_insights`
    handoff_executed = False
    insights_logged = 0
    max_insights_per_turn = 2

    async def search_knowledge_base(query: str) -> str:
        """Busca documentos oficiales del negocio en la colección `business_knowledge`."""
        docs = await vector_store.search_knowledge(query=query, k=rag_top_k)
        if not docs:
            return (
                "No se encontró información sobre esa consulta en la base de conocimiento. "
                "No inventes datos; considerá registrar un `knowledge_gap` si es relevante."
            )

        blocks: list[str] = []
        for idx, doc in enumerate(docs, start=1):
            title = doc.metadata.get("title", f"Documento {idx}")
            blocks.append(f"### {title}\n{doc.page_content}")
        return "\n\n---\n\n".join(blocks)

    async def upsert_lead(
        name: str | None = None,
        email: str | None = None,
        company: str | None = None,
        interest: str | None = None,
        summary: str | None = None,
        status: Literal["new", "qualifying", "qualified", "closed"] | None = None,
        extra_data: dict[str, Any] | None = None,
    ) -> str:
        """Guarda o actualiza incrementalmente la ficha del lead en PostgreSQL."""
        lead_status = LeadStatus(status) if status else None
        lead = await lead_repo.upsert(
            chat_id=chat_id,
            channel=channel,
            name=name,
            email=email,
            company=company,
            interest=interest,
            summary=summary,
            status=lead_status,
            extra_data=extra_data,
        )
        return (
            f"Lead actualizado correctamente (status={lead.status}, "
            f"name={lead.name or 'sin nombre'}, interest={lead.interest or 'sin definir'})."
        )

    async def handoff_to_human(reason: str, summary: str) -> str:
        """Pausa el bot para este chat, marca el lead como derivado y avisa al equipo."""
        nonlocal handoff_executed
        if handoff_executed:
            return "La derivación ya fue registrada en este turno; no es necesario repetirla."
        handoff_executed = True

        lead = await lead_repo.upsert(
            chat_id=chat_id,
            channel=channel,
            summary=summary,
            status=LeadStatus.HANDED_OFF,
            bot_paused=True,
        )

        # Notificación proactiva al WhatsApp del dueño/equipo comercial si está configurado
        if owner_whatsapp_chat_id:
            try:
                await messaging_channel.send_text(
                    chat_id=owner_whatsapp_chat_id,
                    text=_format_handoff_alert(chat_id, lead, reason, summary),
                )
            except Exception:
                # Nunca rompemos el handoff en DB si falla el aviso externo
                logger.exception("No se pudo enviar la alerta de handoff al dueño.")

        return (
            "Derivación registrada con éxito y bot pausado para este chat. "
            "Confirmale amablemente al cliente que un asesor humano seguirá la charla."
        )

    async def log_sales_insight(
        category: InsightCategory,
        summary: str,
    ) -> str:
        """Guarda un insight comercial en la colección vectorial `sales_insights`."""
        nonlocal insights_logged
        if insights_logged >= max_insights_per_turn:
            return "Límite de insights por turno alcanzado; continuá respondiendo al cliente."
        insights_logged += 1

        record = await vector_store.add_insight(
            category=category.value,
            summary=summary,
            chat_id=chat_id,
        )
        return f"Insight registrado ({record.id}, category={category.value})."

    return [
        StructuredTool.from_function(
            coroutine=search_knowledge_base,
            name="search_knowledge_base",
            description=(
                "Busca información oficial del negocio (servicios, precios, alcances, "
                "tiempos y preguntas frecuentes). Usala siempre antes de dar datos concretos."
            ),
            args_schema=SearchKnowledgeInput,
        ),
        StructuredTool.from_function(
            coroutine=upsert_lead,
            name="upsert_lead",
            description=(
                "Guarda o actualiza los datos del prospecto actual (nombre, empresa, email, "
                "interés, resumen y campos extra) en el CRM de PostgreSQL."
            ),
            args_schema=UpsertLeadInput,
        ),
        StructuredTool.from_function(
            coroutine=handoff_to_human,
            name="handoff_to_human",
            description=(
                "Deriva el chat a un asesor humano, pausa las respuestas automáticas del bot "
                "y envía un resumen al equipo comercial."
            ),
            args_schema=HandoffToHumanInput,
        ),
        StructuredTool.from_function(
            coroutine=log_sales_insight,
            name="log_sales_insight",
            description=(
                "Registra una duda sin respuesta, objeción, dolor del cliente o señal de compra "
                "para análisis posterior del administrador."
            ),
            args_schema=LogSalesInsightInput,
        ),
    ]
