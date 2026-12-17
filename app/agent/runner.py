"""Ejecutor simple y transparente del loop de tool calling (sin LangGraph).

Para un agente vendedor consultivo, un bucle explícito con `langchain-core`
(`llm.bind_tools(tools)`) ofrece tres ventajas frente a un grafo complejo:
1. Cero dependencias adicionales y trazabilidad total paso a paso.
2. Límite estricto de iteraciones (`max_tool_iterations`) para controlar latencia y costos.
3. Manejo tolerante de errores por tool: si una tool falla, se devuelve el error
   controlado al modelo para que responda con criterio en vez de crashear.
"""

import logging
from typing import Any

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import (
    AIMessage,
    BaseMessage,
    HumanMessage,
    SystemMessage,
    ToolMessage,
)
from langchain_core.tools import BaseTool

from app.core.exceptions import AgentExecutionError
from app.db.models import Message, MessageRole

logger = logging.getLogger(__name__)


def extract_message_text(content: Any) -> str:
    """Normaliza el contenido de un AIMessage (string o lista de bloques) a texto plano."""
    if isinstance(content, str):
        return content.strip()
    if isinstance(content, list):
        parts: list[str] = []
        for item in content:
            if isinstance(item, str):
                parts.append(item)
            elif isinstance(item, dict) and item.get("type") == "text":
                parts.append(str(item.get("text", "")))
        return "\n".join(p.strip() for p in parts if p.strip()).strip()
    return str(content).strip()


class AgentRunner:
    """Orquesta el intercambio de mensajes entre el historial, el LLM y sus tools."""

    def __init__(
        self,
        *,
        chat_model: BaseChatModel,
        system_prompt: str,
        max_tool_iterations: int = 5,
    ) -> None:
        self._chat_model = chat_model
        self._system_prompt = system_prompt
        self._max_tool_iterations = max_tool_iterations

    async def run(
        self,
        *,
        history: list[Message],
        tools: list[BaseTool],
    ) -> str:
        """Ejecuta el turno del agente y devuelve el texto final para el usuario."""
        messages = self._build_messages(history)
        tools_by_name: dict[str, BaseTool] = {tool.name: tool for tool in tools}
        # `bind_tools` expone los schemas Pydantic de cada tool al modelo LLM
        bound_model = self._chat_model.bind_tools(tools) if tools else self._chat_model

        for iteration in range(self._max_tool_iterations):
            try:
                ai_response = await bound_model.ainvoke(messages)
            except Exception as exc:
                raise AgentExecutionError(f"Error invocando al modelo LLM: {exc}") from exc

            messages.append(ai_response)
            tool_calls = getattr(ai_response, "tool_calls", None) or []

            # Si el modelo no solicitó más tools, tenemos la respuesta final para el cliente
            if not tool_calls:
                reply = extract_message_text(ai_response.content)
                if reply:
                    return reply
                break

            tool_names = [str(call.get("name", "")) for call in tool_calls]
            logger.info(
                "Iteración %d/%d: ejecutando %d tool(s): %s.",
                iteration + 1,
                self._max_tool_iterations,
                len(tool_calls),
                ", ".join(tool_names),
            )
            for call in tool_calls:
                messages.append(await self._execute_tool_call(call, tools_by_name))

        # Si se alcanzó el tope de iteraciones de tools, pedimos una respuesta final sin tools
        try:
            fallback_response = await self._chat_model.ainvoke(messages)
            reply = extract_message_text(fallback_response.content)
            if reply:
                return reply
        except Exception as exc:
            raise AgentExecutionError(f"Error en respuesta final del agente: {exc}") from exc

        return (
            "Disculpá, tuve un inconveniente momentáneo para procesar tu consulta. "
            "¿Podrías repetírmela en un mensaje?"
        )

    def _build_messages(self, history: list[Message]) -> list[BaseMessage]:
        """Convierte el historial ORM en mensajes LangChain anteponiendo el system prompt."""
        messages: list[BaseMessage] = [SystemMessage(content=self._system_prompt)]
        for item in history:
            if item.role == MessageRole.USER.value:
                messages.append(HumanMessage(content=item.content))
            else:
                messages.append(AIMessage(content=item.content))
        return messages

    async def _execute_tool_call(
        self,
        call: dict[str, Any],
        tools_by_name: dict[str, BaseTool],
    ) -> ToolMessage:
        """Ejecuta una sola llamada de tool y encapsula el resultado o error en `ToolMessage`."""
        tool_name = str(call.get("name", ""))
        tool_args = call.get("args", {})
        tool_call_id = str(call.get("id", tool_name))

        tool = tools_by_name.get(tool_name)
        if tool is None:
            tool_output = f"Error: herramienta desconocida '{tool_name}'."
        else:
            try:
                raw_result = await tool.ainvoke(tool_args)
                tool_output = str(raw_result)
            except Exception as exc:
                # Devolvemos el error al LLM para que responda sin romper el turno
                logger.exception("Error ejecutando tool '%s'.", tool_name)
                tool_output = f"Error al ejecutar {tool_name}: {exc}"

        # El `tool_call_id` vincula cada resultado con la llamada exacta del LLM
        return ToolMessage(content=tool_output, tool_call_id=tool_call_id)
