import json
import unittest
from contextlib import asynccontextmanager

import httpx

from server.api import create_app


class ChatTests(unittest.IsolatedAsyncioTestCase):
    @asynccontextmanager
    async def client(self, upstream):
        app = create_app(ollama_transport=httpx.MockTransport(upstream))
        async with app.router.lifespan_context(app), httpx.AsyncClient(
            base_url="http://127.0.0.1",
            transport=httpx.ASGITransport(app=app),
        ) as client:
            yield client

    async def test_chat_forwards_only_answer_text_and_completes(self):
        def upstream(request):
            self.assertEqual(request.method, "POST")
            self.assertEqual(str(request.url), "http://127.0.0.1:11434/api/chat")
            self.assertEqual(json.loads(request.content), {
                "model": "qwen3:8b",
                "messages": [{"role": "user", "content": "Hello!"}],
                "stream": True,
                "think": False,
                "options": {"num_ctx": 4096},
            })
            return httpx.Response(200, text=(
                '{"message":{"thinking":"internal"},"done":false}\n'
                '{"message":{"content":"Hi"},"done":false}\n'
                '{"message":{"content":" there!"},"done":true}\n'
            ))

        async with self.client(upstream) as client:
            response = await client.post("/v1/chat", json={"prompt": " Hello! "})

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["content-type"], "application/x-ndjson")
        self.assertEqual(response.headers["cache-control"], "no-store")
        self.assertEqual([json.loads(line) for line in response.iter_lines()], [
            {"type": "delta", "text": "Hi"},
            {"type": "delta", "text": " there!"},
            {"type": "done", "model": "qwen3:8b"},
        ])

    async def test_health_and_validation_do_not_call_ollama(self):
        def upstream(_):
            self.fail("Ollama should not be called")

        async with self.client(upstream) as client:
            self.assertEqual((await client.get("/healthz")).json(), {"status": "ok"})
            for prompt in ("", "  ", "x" * 8001):
                with self.subTest(length=len(prompt)):
                    response = await client.post("/v1/chat", json={"prompt": prompt})
                    self.assertEqual(response.status_code, 422)

    async def test_rejects_nonlocal_host_header(self):
        def upstream(_):
            self.fail("Ollama should not be called")

        async with self.client(upstream) as client:
            response = await client.get("/healthz", headers={"Host": "example.com"})

        self.assertEqual(response.status_code, 400)

    async def test_missing_model_has_install_hint(self):
        async with self.client(lambda _: httpx.Response(404)) as client:
            response = await client.post("/v1/chat", json={"prompt": "Hello"})

        event = json.loads(response.text)
        self.assertEqual(event["type"], "error")
        self.assertIn("ollama pull qwen3:8b", event["message"])

    async def test_ollama_offline_has_startup_hint(self):
        def upstream(request):
            raise httpx.ConnectError("Connection refused", request=request)

        async with self.client(upstream) as client:
            response = await client.post("/v1/chat", json={"prompt": "Hello"})

        event = json.loads(response.text)
        self.assertEqual(event["type"], "error")
        self.assertIn("ollama serve", event["message"])

    async def test_stream_failures_emit_error_instead_of_done(self):
        for end in ("", "invalid JSON\n", '{"error":"private upstream details"}\n'):
            with self.subTest(end=end):
                body = '{"message":{"content":"Hi"},"done":false}\n' + end
                async with self.client(lambda _: httpx.Response(200, text=body)) as client:
                    response = await client.post("/v1/chat", json={"prompt": "Hello"})

                delta, error = (json.loads(line) for line in response.iter_lines())
                self.assertEqual(delta, {"type": "delta", "text": "Hi"})
                self.assertEqual(error["type"], "error")
                self.assertNotIn("private upstream details", error["message"])
