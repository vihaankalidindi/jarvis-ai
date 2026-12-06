"""Send complete tool observations back to Ollama until it can answer."""

import asyncio
import json
from collections.abc import AsyncGenerator, Callable
from contextlib import aclosing
from dataclasses import dataclass

import httpx

from server.ollama.chat import Message, OllamaError, ToolCall, stream_chat

from .permissions import ToolResult

MAX_TOOL_CALLS = 6
MAX_RESULT_CHARS = 3500


class AgentInterrupted(OllamaError):
    """A turn that used tools cannot be retried on another model."""


@dataclass(frozen=True)
class Approval:
    id: str
    summary: str


async def run_agent(
    client: httpx.AsyncClient,
    messages: list[Message],
    *,
    model: str,
    tools: list[Message],
    invoke: Callable[[ToolCall], ToolResult],
) -> AsyncGenerator[str | Approval, None]:
    messages = list(messages)
    used_calls = 0
    try:
        while True:
            content: list[str] = []
            thinking: list[str] = []
            calls: list[ToolCall] = []
            showed_text = False
            async with aclosing(stream_chat(client, messages, model=model, tools=tools)) as chunks:
                async for chunk in chunks:
                    calls.extend(chunk.calls)
                    if used_calls + len(calls) > MAX_TOOL_CALLS:
                        yield "I reached the tool limit for this turn. Try a smaller request."
                        return
                    if chunk.content:
                        content.append(chunk.content)
                        if not calls:
                            showed_text = True
                            yield chunk.content
                    if chunk.thinking:
                        thinking.append(chunk.thinking)

            if not calls:
                if used_calls and not content:
                    raise AgentInterrupted("Ollama did not answer after using tools.")
                return

            if showed_text:
                yield "\n\n"
            assistant: Message = {
                "role": "assistant",
                "content": "".join(content),
                "tool_calls": [call.message() for call in calls],
            }
            if thinking:
                assistant["thinking"] = "".join(thinking)
            messages.append(assistant)
            used_calls += len(calls)
            for call in calls:
                result = await asyncio.to_thread(invoke, call)
                if "id" in result:
                    yield Approval(result["id"], result["summary"])
                    return
                text = result["text"]
                if len(text) > MAX_RESULT_CHARS:
                    text = text[:MAX_RESULT_CHARS] + "\n[Tool result truncated]"
                messages.append(
                    {
                        "role": "tool",
                        "tool_name": call.name,
                        "content": json.dumps({"data": text}, ensure_ascii=False),
                    }
                )
    except OllamaError as exc:
        if used_calls and not isinstance(exc, AgentInterrupted):
            raise AgentInterrupted(str(exc)) from exc
        raise
