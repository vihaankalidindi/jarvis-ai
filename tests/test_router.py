import json
import unittest
from contextlib import asynccontextmanager

import httpx

from server.api import create_app
from server.ollama.free_cloud import BILLING_URL, CLOUD_MODEL, GENERATE_URL, KEY_LOOKUP_URL, FreeCloudConfig
from server.ollama.router import FAST_MODEL, VISION_MODEL, routes


class RouterTests(unittest.TestCase):
    def test_mac_routes_by_task(self):
        cases = {
            "How long is a day?": FAST_MODEL,
            "Write a Python function": "devstral:24b",
            "Prove this statement step by step": "gpt-oss:20b",
        }
        for prompt, model in cases.items():
            with self.subTest(prompt=prompt):
                self.assertEqual(routes(prompt, "auto", "mac", has_image=False)[0].model, model)

    def test_desktop_uses_models_sized_for_its_gpu(self):
        reasoning = routes("Explain", "reasoning", "desktop", has_image=False)[0]
        code = routes("Debug", "code", "desktop", has_image=False)[0]
        vision = routes("Describe", "fast", "desktop", has_image=True)[0]
        self.assertEqual(reasoning.model, FAST_MODEL)
        self.assertIn("weaker", reasoning.notice)
        self.assertEqual(code.model, "qwen2.5-coder:7b")
        self.assertEqual(vision.model, VISION_MODEL)


class RoutedChatTests(unittest.IsolatedAsyncioTestCase):
    @asynccontextmanager
    async def client(self, ollama, cloud):
        app = create_app(
            ollama_transport=httpx.MockTransport(ollama),
            cloud_transport=httpx.MockTransport(cloud),
            cloud_config=FreeCloudConfig("test-key", "test-token"),
            profile="mac",
        )
        async with app.router.lifespan_context(app), httpx.AsyncClient(
            base_url="http://127.0.0.1", transport=httpx.ASGITransport(app=app),
        ) as client:
            yield client

    def unexpected_cloud_request(self, _):
        self.fail("Called Google without satisfying fallback requirements")

    async def test_image_routes_to_local_vision_and_stays_local_on_failure(self):
        image = "iVBORw0KGgo="

        def ollama(request):
            payload = json.loads(request.content)
            self.assertEqual(payload["model"], VISION_MODEL)
            self.assertEqual(payload["messages"][-1]["images"], [image])
            return httpx.Response(404)

        async with self.client(ollama, self.unexpected_cloud_request) as client:
            response = await client.post("/v1/chat", json={
                "prompt": "Describe this photo", "image": image, "allow_free_cloud": True,
            })
        self.assertEqual(response.json()["type"], "error")

    async def test_specialized_model_failure_uses_fast_model_before_considering_cloud(self):
        attempted = []

        def ollama(request):
            model = json.loads(request.content)["model"]
            attempted.append(model)
            if model == FAST_MODEL:
                return httpx.Response(200, text='{"message":{"content":"Local answer"},"done":true}\n')
            return httpx.Response(404)

        async with self.client(ollama, self.unexpected_cloud_request) as client:
            response = await client.post("/v1/chat", json={
                "prompt": "Make a plan", "allow_free_cloud": True,
            })

        self.assertEqual(attempted, ["gpt-oss:20b", FAST_MODEL])
        self.assertEqual([json.loads(line)["type"] for line in response.iter_lines()], [
            "notice", "delta", "done",
        ])

    async def test_cloud_requires_explicit_boolean_approval(self):
        async with self.client(lambda _: httpx.Response(404), self.unexpected_cloud_request) as client:
            denied = await client.post("/v1/chat", json={"prompt": "Hello"})
            invalid = await client.post("/v1/chat", json={"prompt": "Hello", "allow_free_cloud": "yes"})

        self.assertEqual(denied.json()["type"], "error")
        self.assertEqual(invalid.status_code, 422)

    async def test_billing_linked_or_unknown_project_cannot_receive_prompt(self):
        for billing in ({"billingEnabled": True}, {}, {"billingEnabled": False, "billingAccountName": "linked"}):
            with self.subTest(billing=billing):
                def cloud(request):
                    self.assertEqual(request.method, "GET")
                    if str(request.url).startswith(KEY_LOOKUP_URL):
                        return httpx.Response(200, json={"parent": "projects/42/locations/global"})
                    self.assertEqual(str(request.url), BILLING_URL.format(project="42"))
                    return httpx.Response(200, json=billing)

                async with self.client(lambda _: httpx.Response(404), cloud) as client:
                    response = await client.post("/v1/chat", json={"prompt": "Hello", "allow_free_cloud": True})
                self.assertEqual(response.json()["type"], "error")

    async def test_verified_free_project_receives_approved_prompt(self):
        calls = []

        def cloud(request):
            calls.append(request.method)
            if str(request.url).startswith(KEY_LOOKUP_URL):
                self.assertEqual(request.url.params["keyString"], "test-key")
                return httpx.Response(200, json={"parent": "projects/42/locations/global"})
            if request.method == "GET":
                self.assertEqual(str(request.url), BILLING_URL.format(project="42"))
                return httpx.Response(200, json={"billingEnabled": False})
            self.assertEqual(str(request.url), GENERATE_URL)
            self.assertEqual(request.headers["x-goog-api-key"], "test-key")
            self.assertEqual(json.loads(request.content), {"contents": [{"parts": [{"text": "Hello"}]}]})
            return httpx.Response(200, json={"candidates": [{"content": {"parts": [{"text": "Hi!"}]}}]})

        async with self.client(lambda _: httpx.Response(404), cloud) as client:
            response = await client.post("/v1/chat", json={"prompt": "Hello", "allow_free_cloud": True})

        self.assertEqual(calls, ["GET", "GET", "POST"])
        notice, delta, done = map(json.loads, response.iter_lines())
        self.assertIn("free cloud model", notice["message"])
        self.assertEqual(delta["text"], "Hi!")
        self.assertEqual(done["model"], CLOUD_MODEL)
