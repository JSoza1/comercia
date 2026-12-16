"""Tests unitarios del `AgentRunner` (loop de tool calling sin llamadas externas)."""

from typing import Any

import pytest
from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.tools import BaseTool, StructuredTool
from pydantic import BaseModel

from app.agent.runner import AgentRunner
from app.db.models import Message, MessageRole


class _EchoInput(BaseModel):
    query: str


class _FakeChatModel:
    """Mock mínimo compatible con `bind_tools` y `ainvoke` para probar el runner."""

    def __init__(self, responses: list[AIMessage]) -> None:
        self._responses = list(responses)
        self.calls: int = 0

    def bind_tools(self, tools: list[BaseTool]) -> "_FakeChatModel":
        return self

    async def ainvoke(self, messages: list[BaseMessage], **kwargs: Any) -> AIMessage:
        self.calls += 1
        return self._responses.pop(0)


@pytest.mark.asyncio
async def test_agent_runner_executes_tool_and_returns_final_reply() -> None:
    """El runner debe invocar la tool solicitada y devolver la respuesta final del modelo."""
    invoked_queries: list[str] = []

    async def fake_search(query: str) -> str:
        invoked_queries.append(query)
        return "Landing Page Base: USD 250."

    tool = StructuredTool.from_function(
        coroutine=fake_search,
        name="search_knowledge_base",
        description="Busca información del negocio.",
        args_schema=_EchoInput,
    )

    fake_model = _FakeChatModel(
        responses=[
            AIMessage(
                content="",
                tool_calls=[
                    {
                        "name": "search_knowledge_base",
                        "args": {"query": "precio landing"},
                        "id": "call-1",
                    }
                ],
            ),
            AIMessage(content="La Landing Page Base cuesta USD 250 en pago único."),
        ]
    )

    runner = AgentRunner(
        chat_model=fake_model,  # type: ignore[arg-type]
        system_prompt="Sos un asistente comercial.",
        max_tool_iterations=3,
    )
    history = [
        Message(
            chat_id="54911@c.us",
            channel="waha",
            role=MessageRole.USER.value,
            content="¿Cuánto sale una landing?",
        )
    ]

    reply = await runner.run(history=history, tools=[tool])

    assert invoked_queries == ["precio landing"]
    assert "USD 250" in reply
    assert fake_model.calls == 2
