import json
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import httpx

from server.api import create_app
from server.storage import Store
from server.tools import ToolError, Toolbox


class ToolTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.store = Store(self.root / "database" / "state.sqlite3")
        self.toolbox = Toolbox(self.store, roots=(self.root / "approved",))

    def test_reminder_is_created_once_after_owner_approves(self):
        due = (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat()
        proposal = self.toolbox.invoke("mac", "reminder_create", {"title": "Call Alex", "due": due})
        self.assertEqual(self.store.alarms(), [])
        self.assertIn("Call Alex", proposal["summary"])
        with self.assertRaises(ToolError):
            self.toolbox.decide("phone", proposal["id"], True)
        self.toolbox.decide("mac", proposal["id"], True)
        with self.assertRaises(ToolError):
            self.toolbox.decide("mac", proposal["id"], True)
        self.assertEqual([item["title"] for item in self.store.alarms()], ["Call Alex"])
        self.assertEqual([entry["status"] for entry in self.store.audit()], ["completed", "approved", "pending"])

    def test_declined_reminder_does_not_run(self):
        due = (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat()
        proposal = self.toolbox.invoke("mac", "reminder_create", {"title": "Call Alex", "due": due})
        self.toolbox.decide("mac", proposal["id"], False)
        self.assertEqual(self.store.alarms(), [])
        self.assertEqual(self.store.audit()[0]["status"], "denied")

    def test_file_read_is_limited_to_configured_roots(self):
        allowed = self.root / "approved"
        allowed.mkdir()
        (allowed / "schedule.txt").write_text("class at 9", encoding="utf-8")
        result = self.toolbox.invoke("mac", "file_read", {"path": "schedule.txt"})
        self.assertEqual(result, {"text": "class at 9"})
        escaped = self.toolbox.invoke("mac", "file_read", {"path": "../secret.txt"})
        self.assertIn("inside an approved", escaped["text"])

    def test_calendar_read_runs_without_confirmation(self):
        mac = Toolbox(self.store, apple=Path("mac-bridge"))
        date = datetime.now(timezone.utc)
        args = {"start": date.isoformat(), "end": (date + timedelta(days=1)).isoformat()}
        with patch("server.tools.apple_call", return_value="2 p.m. class") as bridge:
            self.assertEqual(mac.invoke("mac", "calendar_list", args), {"text": "2 p.m. class"})
            self.assertEqual(bridge.call_args.args[:2], (Path("mac-bridge"), "calendar-list"))


class ToolChatTests(unittest.IsolatedAsyncioTestCase):
    async def test_chat_proposal_confirmation_and_normal_audit_endpoint(self):
        with TemporaryDirectory() as directory:
            store = Store(Path(directory) / "state.db")
            due = (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat()

            def ollama(request):
                names = [tool["function"]["name"] for tool in json.loads(request.content)["tools"]]
                self.assertIn("reminder_create", names)
                return httpx.Response(200, text=json.dumps({"done": True, "message": {"tool_calls": [
                    {"function": {"name": "reminder_create", "arguments": {"title": "Call Alex", "due": due}}},
                ]}}) + "\n")

            app = create_app(ollama_transport=httpx.MockTransport(ollama), toolbox=Toolbox(store))
            async with app.router.lifespan_context(app), httpx.AsyncClient(
                transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1",
            ) as client:
                answer = await client.post("/v1/chat", json={"prompt": "Remind me to call Alex in an hour"})
                proposal, _, done = map(json.loads, answer.iter_lines())
                self.assertEqual(proposal["type"], "approval")
                self.assertEqual(done["type"], "done")
                self.assertEqual((await client.get("/v1/alarms")).json(), [])
                result = await client.post(f"/v1/approvals/{proposal['id']}", json={"approved": True})
                self.assertEqual(result.status_code, 200)
                self.assertEqual(len((await client.get("/v1/alarms")).json()), 1)
                self.assertEqual((await client.get("/v1/audit")).json()[0]["status"], "completed")
