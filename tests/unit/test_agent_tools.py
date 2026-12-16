"""Tests unitarios de las 4 tools tipadas del agente (`app/agent/tools.py`)."""

from typing import Any

import pytest
from langchain_core.documents import Document

from app.agent.tools import build_agent_tools
from app.db.models import Lead, LeadStatus
from app.rag.vectorstore import StoredVectorRecord


class _FakeLeadRepo:
    """Mock en memoria de `LeadRepository` para probar `upsert_lead` y `handoff_to_human`."""

    def __init__(self) -> None:
        self.leads: dict[str, Lead] = {}

    async def upsert(
        self,
        chat_id: str,
        *,
        channel: str = "waha",
        name: str | None = None,
        email: str | None = None,
        company: str | None = None,
        interest: str | None = None,
        summary: str | None = None,
        extra_data: dict[str, Any] | None = None,
        status: LeadStatus | None = None,
        bot_paused: bool | None = None,
    ) -> Lead:
        lead = self.leads.get(chat_id)
        if lead is None:
            lead = Lead(
                chat_id=chat_id,
                channel=channel,
                status=(status or LeadStatus.NEW).value,
                bot_paused=False,
                extra_data={},
            )
            self.leads[chat_id] = lead

        if name is not None:
            lead.name = name
        if email is not None:
            lead.email = email
        if company is not None:
            lead.company = company
        if interest is not None:
            lead.interest = interest
        if summary is not None:
            lead.summary = summary
        if status is not None:
            lead.status = status.value
        if bot_paused is not None:
            lead.bot_paused = bot_paused
        if extra_data:
            merged = dict(lead.extra_data or {})
            merged.update(extra_data)
            lead.extra_data = merged
        return lead


class _FakeVectorStore:
    """Mock en memoria de `DualVectorStore` para probar RAG e insights."""

    def __init__(self) -> None:
        self.insights: list[StoredVectorRecord] = []

    async def search_knowledge(self, query: str, k: int = 4) -> list[Document]:
        return [
            Document(
                page_content="Plan Landing Page Base: USD 250.",
                metadata={"title": "Landing Page"},
            )
        ]

    async def add_insight(
        self,
        *,
        category: str,
        summary: str,
        chat_id: str | None = None,
    ) -> StoredVectorRecord:
        record = StoredVectorRecord(
            id="insight-001",
            content=summary,
            metadata={"category": category, "chat_id": chat_id},
        )
        self.insights.append(record)
        return record


class _FakeChannel:
    """Mock del protocolo `MessagingChannel` para capturar alertas de handoff."""

    def __init__(self) -> None:
        self.sent_messages: list[tuple[str, str]] = []

    async def send_text(self, chat_id: str, text: str) -> None:
        self.sent_messages.append((chat_id, text))

    async def send_seen(self, chat_id: str) -> None:
        return None

    async def start_typing(self, chat_id: str) -> None:
        return None

    async def stop_typing(self, chat_id: str) -> None:
        return None


@pytest.mark.asyncio
async def test_tools_workflow_and_handoff() -> None:
    """Verifica búsqueda RAG, upsert de lead, insight y pausa del bot en handoff."""
    lead_repo = _FakeLeadRepo()
    vector_store = _FakeVectorStore()
    channel = _FakeChannel()

    tools = build_agent_tools(
        chat_id="5491100001111@c.us",
        channel="waha",
        lead_repo=lead_repo,  # type: ignore[arg-type]
        vector_store=vector_store,  # type: ignore[arg-type]
        messaging_channel=channel,
        owner_whatsapp_chat_id="5491199998888@c.us",
    )
    by_name = {tool.name: tool for tool in tools}

    kb_result = await by_name["search_knowledge_base"].ainvoke({"query": "landing"})
    assert "USD 250" in str(kb_result)

    await by_name["upsert_lead"].ainvoke(
        {
            "name": "Sofía",
            "company": "Estudio Norte",
            "interest": "Landing Page",
            "status": "qualifying",
            "extra_data": {"has_domain": False},
        }
    )
    lead = lead_repo.leads["5491100001111@c.us"]
    assert lead.name == "Sofía"
    assert lead.extra_data == {"has_domain": False}

    await by_name["log_sales_insight"].ainvoke(
        {
            "category": "objection",
            "summary": "Consultó si se puede pagar en cuotas sin interés.",
        }
    )
    assert len(vector_store.insights) == 1

    await by_name["handoff_to_human"].ainvoke(
        {
            "reason": "Quiere contratar",
            "summary": "Sofía quiere contratar Landing Page Base.",
        }
    )
    assert lead.bot_paused is True
    assert lead.status == LeadStatus.HANDED_OFF.value
    assert len(channel.sent_messages) == 1
    assert channel.sent_messages[0][0] == "5491199998888@c.us"
    assert "Sofía" in channel.sent_messages[0][1]
