import json
import unittest

import httpx

from clients.terminal import JARVIS_URL, ChatError, answer_fragments


class TerminalTests(unittest.TestCase):
    def client(self, upstream):
        return httpx.Client(base_url=JARVIS_URL, transport=httpx.MockTransport(upstream))

    def test_yields_fragments_verbatim(self):
        def server(request):
            self.assertEqual(request.url.path, "/v1/chat")
            self.assertEqual(json.loads(request.content), {"prompt": "Hi"})
            return httpx.Response(200, text=(
                '{"type":"delta","text":"Hello"}\n'
                '{"type":"delta","text":" 🌍"}\n'
                '{"type":"done","model":"qwen3:8b"}\n'
            ))

        with self.client(server) as client:
            self.assertEqual(list(answer_fragments(client, "Hi")), ["Hello", " 🌍"])

    def test_surfaces_server_error(self):
        with self.client(lambda _: httpx.Response(
            200, text='{"type":"error","message":"Ollama is unavailable."}\n'
        )) as client:
            with self.assertRaisesRegex(ChatError, "Ollama is unavailable"):
                list(answer_fragments(client, "Hello"))

    def test_truncated_answer_does_not_report_success(self):
        with self.client(lambda _: httpx.Response(
            200, text='{"type":"delta","text":"Hello"}\n'
        )) as client:
            fragments = answer_fragments(client, "Hi")
            self.assertEqual(next(fragments), "Hello")
            with self.assertRaisesRegex(ChatError, "before completing"):
                next(fragments)
