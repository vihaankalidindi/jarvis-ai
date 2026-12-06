import json
from collections.abc import AsyncGenerator
from contextlib import aclosing
from dataclasses import dataclass
from typing import Any

import httpx

from .router import FAST_MODEL

type Message = dict[str, Any]


class OllamaError(RuntimeError):
    """An Ollama failure safe to display to the client."""


@dataclass(frozen=True)
class ToolCall:
    name: str
    arguments: dict[str, Any]

    def message(self) -> Message:
        return {"function": {"name": self.name, "arguments": self.arguments}}


@dataclass(frozen=True)
class AssistantChunk:
    content: str
    thinking: str
    calls: tuple[ToolCall, ...]


def user_message(prompt: str, image: str | None = None) -> Message:
    message: Message = {"role": "user", "content": prompt}
    if image is not None:
        message["images"] = [image]
    return message


def parse_chunk(message: object, *, tool_enabled: bool) -> AssistantChunk:
    if not isinstance(message, dict):
        raise OllamaError("Ollama returned an invalid chat message.")
    content = message.get("content", "")
    thinking = message.get("thinking") or ""
    if not isinstance(content, str) or not isinstance(thinking, str):
        raise OllamaError("Ollama returned an invalid chat message.")
    calls = []
    raw_calls = message.get("tool_calls") if tool_enabled else None
    if raw_calls is not None:
        if not isinstance(raw_calls, list):
            raise OllamaError("Ollama returned invalid tool calls.")
        for call in raw_calls:
            function = call.get("function") if isinstance(call, dict) else None
            if not isinstance(function, dict):
                raise OllamaError("Ollama returned an invalid tool call.")
            name = function.get("name")
            arguments = function.get("arguments")
            if not isinstance(name, str) or not 1 <= len(name) <= 64 or not isinstance(arguments, dict):
                raise OllamaError("Ollama returned an invalid tool call.")
            calls.append(ToolCall(name, arguments))
    return AssistantChunk(content, thinking, tuple(calls))


async def stream_chat(
    client: httpx.AsyncClient,
    messages: list[Message],
    *,
    model: str,
    tools: list[Message] | None = None,
    max_tokens: int | None = None,
) -> AsyncGenerator[AssistantChunk, None]:
    options: dict[str, int] = {"num_ctx": 4096}
    if max_tokens is not None:
        options["num_predict"] = max_tokens
    payload: Message = {
        "model": model,
        "messages": messages,
        "stream": True,
        "options": options,
    }
    if model == FAST_MODEL:
        payload["think"] = False
    if tools:
        payload["tools"] = tools
    try:
        async with client.stream("POST", "/api/chat", json=payload) as response:
            if response.status_code == 404:
                raise OllamaError(f"Ollama could not find {model}. Run `ollama pull {model}`.")
            response.raise_for_status()

            async for line in response.aiter_lines():
                if not line.strip():
                    continue
                event = json.loads(line)
                if not isinstance(event, dict):
                    raise OllamaError("Ollama returned an invalid chat event.")
                if "error" in event:
                    raise OllamaError("Ollama could not generate the answer. Check its server log.")

                yield parse_chunk(event.get("message", {}), tool_enabled=bool(tools))
                if event.get("done") is True:
                    return
    except (httpx.ConnectError, httpx.ConnectTimeout) as exc:
        raise OllamaError("Could not reach local Ollama. Start it with `ollama serve`.") from exc
    except httpx.ReadTimeout as exc:
        raise OllamaError("Local Ollama timed out while generating the answer.") from exc
    except (httpx.RequestError, httpx.HTTPStatusError) as exc:
        raise OllamaError("Local Ollama returned an error. Check its server log.") from exc
    except json.JSONDecodeError as exc:
        raise OllamaError("Ollama returned an invalid chat event.") from exc

    raise OllamaError("Ollama closed the stream before completing the answer.")


async def stream_answer(
    client: httpx.AsyncClient,
    prompt: str,
    *,
    model: str = FAST_MODEL,
    image: str | None = None,
    context: list[Message] | None = None,
    max_tokens: int | None = None,
) -> AsyncGenerator[str, None]:
    messages = [*(context or []), user_message(prompt, image)]
    async with aclosing(stream_chat(client, messages, model=model, max_tokens=max_tokens)) as chunks:
        async for chunk in chunks:
            if chunk.content:
                yield chunk.content
