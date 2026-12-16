"""Servicio analítico para consultar inteligencia comercial (`sales_insights`).

Desacopla el armado de contexto RAG y la invocación al modelo LLM de la capa
HTTP (`app/api/routes/insights.py`), manteniendo los routers delgados.
"""

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import HumanMessage, SystemMessage
from pydantic import BaseModel

from app.agent.prompts import build_admin_insights_prompt
from app.agent.runner import extract_message_text
from app.core.config import Settings
from app.core.exceptions import AgentExecutionError
from app.rag.vectorstore import DualVectorStore, StoredVectorRecord


class InsightsAnalysisResult(BaseModel):
    """Resultado de una consulta analítica del administrador sobre `sales_insights`."""

    answer: str
    sources_count: int
    sources: list[StoredVectorRecord]


class InsightsService:
    """Ejecuta búsquedas vectoriales en `sales_insights` y sintetiza conclusiones."""

    def __init__(
        self,
        *,
        vector_store: DualVectorStore,
        chat_model: BaseChatModel,
        settings: Settings,
    ) -> None:
        self._vector_store = vector_store
        self._chat_model = chat_model
        self._settings = settings

    async def ask(
        self,
        *,
        question: str,
        category: str | None = None,
        top_k: int = 10,
    ) -> InsightsAnalysisResult:
        """Busca insights relevantes y genera un reporte ejecutivo con el LLM."""
        docs = await self._vector_store.search_insights(
            query=question,
            k=top_k,
            category=category,
        )
        if not docs:
            return InsightsAnalysisResult(
                answer="Todavía no hay insights registrados que coincidan con tu consulta.",
                sources_count=0,
                sources=[],
            )

        sources = [
            StoredVectorRecord(
                id=str(doc.id or f"item-{idx}"),
                content=doc.page_content,
                metadata=dict(doc.metadata),
            )
            for idx, doc in enumerate(docs, start=1)
        ]

        context_lines = [
            f"- [{item.metadata.get('category', 'general')} | "
            f"{item.metadata.get('created_at', 'sin fecha')}]: {item.content}"
            for item in sources
        ]
        user_prompt = (
            f"Pregunta del administrador:\n{question}\n\n"
            f"Registros recuperados ({len(sources)}):\n" + "\n".join(context_lines)
        )

        try:
            ai_response = await self._chat_model.ainvoke(
                [
                    SystemMessage(content=build_admin_insights_prompt(self._settings)),
                    HumanMessage(content=user_prompt),
                ]
            )
        except Exception as exc:
            raise AgentExecutionError(
                f"Error al sintetizar insights con el modelo LLM: {exc}"
            ) from exc

        return InsightsAnalysisResult(
            answer=extract_message_text(ai_response.content),
            sources_count=len(sources),
            sources=sources,
        )
