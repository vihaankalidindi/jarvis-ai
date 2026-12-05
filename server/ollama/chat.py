import json
from collections.abc import AsyncIterator
from dataclasses import dataclass

import httpx

from .router import FAST_MODEL

class OllamaError(RuntimeError):
    """An Ollama failure safe to display to the client."""


@dataclass(frozen=True)
class ToolCall:
    name: str
    arguments: dict


async def stream_answer(
    client: httpx.AsyncClient, prompt: str, *, model: str = FAST_MODEL, image: str | None = None,
    tools: list[dict] | None = None, context: list[dict] | None = None,
) -> AsyncIterator[str | ToolCall]:
    message = {"role": "user", "content": prompt}
    if image is not None:
        message["images"] = [image]
    payload = {
        "model": model,
        "messages": [*(context or []), message],
        "stream": True,
        "options": {"num_ctx": 4096},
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

                message = event.get("message", {})
                if not isinstance(message, dict) or not isinstance(message.get("content", ""), str):
                    raise OllamaError("Ollama returned an invalid chat message.")
                if fragment := message.get("content"):
                    yield fragment
                if tools:
                    calls = message.get("tool_calls") or []
                    if not isinstance(calls, list):
                        raise OllamaError("Ollama returned invalid tool calls.")
                    for call in calls:
                        if not isinstance(call, dict) or not isinstance(call.get("function"), dict):
                            raise OllamaError("Ollama returned an invalid tool call.")
                        function = call.get("function", {})
                        name = function.get("name")
                        args = function.get("arguments")
                        if isinstance(name, str) and isinstance(args, dict):
                            yield ToolCall(name, args)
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
