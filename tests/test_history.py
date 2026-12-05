import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import httpx

from server.api import create_app
from server.storage import Store
from server.tools import Toolbox


class HistoryTests(unittest.IsolatedAsyncioTestCase):
    async def test_shared_history_is_committed_and_used_in_follow_up(self):
        received = []

        def upstream(request):
            received.append(json.loads(request.content)["messages"])
            return httpx.Response(200, text='{"done":true,"message":{"content":"Got it."}}\n')

        with TemporaryDirectory() as directory:
            app = create_app(
                ollama_transport=httpx.MockTransport(upstream),
                toolbox=Toolbox(Store(Path(directory) / "state.sqlite3")),
            )
            async with app.router.lifespan_context(app), httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1",
            ) as client:
                await client.post("/v1/chat", json={"prompt": "I'm learning algebra."})
                messages = (await client.get("/v1/history")).json()
                self.assertEqual([entry["content"] for entry in messages], ["I'm learning algebra.", "Got it."])
                await client.post("/v1/chat", json={"prompt": "What should I learn next?"})
                self.assertEqual(received[1][-3], {"role": "user", "content": "I'm learning algebra."})
