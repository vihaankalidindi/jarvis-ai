import json

import httpx
import pytest

from core.memory import MemoryDraft
from server.api import create_app
from server.memory import DIMENSIONS, Memory
from server.storage import Store
from server.tools import Toolbox


@pytest.mark.asyncio
async def test_project_memory_search_context_and_reviewed_edits(tmp_path):
    store = Store(tmp_path / "jarvis.sqlite3")
    memory = Memory(store)
    models_seen = []
    payloads_seen = []

    def ollama(request):
        payload = json.loads(request.content)
        if request.url.path == "/api/embed":
            return httpx.Response(200, json={"embeddings": [[1.0] + [0.0] * (DIMENSIONS - 1)]})
        models_seen.append(payload["model"])
        payloads_seen.append(payload)
        return httpx.Response(200, text='{"done":true,"message":{"content":"The red sensor."}}\n')

    app = create_app(
        memory=memory,
        toolbox=Toolbox(store),
        ollama_transport=httpx.MockTransport(ollama),
        fast_model="fixture-chat:3b",
        planning_model="fixture-plan:4b",
    )
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1"
        ) as client,
    ):
        mint = {"kind": "goal", "text": "Calibrate the red sensor.", "project": "mint"}
        spruce = {"kind": "document", "text": "Spare battery inventory.", "project": "spruce"}
        mint_id = (await client.post("/v1/memory", json=mint)).json()["id"]
        spruce_id = (await client.post("/v1/memory", json=spruce)).json()["id"]
        records = (await client.get("/v1/memory", params={"before": spruce_id})).json()
        assert [row["id"] for row in records] == [mint_id]
        search = await client.post(
            "/v1/memory/search", json={"query": "battery", "project": "spruce"}
        )
        assert [row["id"] for row in search.json()] == [spruce_id]

        for intent in ("fast", "reasoning"):
            chat = await client.post(
                "/v1/chat",
                json={
                    "prompt": "What is the mint goal?",
                    "project": "mint",
                    "intent": intent,
                },
            )
            assert json.loads(chat.text.splitlines()[-1])["type"] == "done"

        edit = await client.post(
            f"/v1/memory/{mint_id}/change",
            json={
                "replacement": {"kind": "note", "text": "Sensor calibrated.", "project": "spruce"},
            },
        )
        token = edit.json()["id"]
        assert "'spruce'" in edit.json()["summary"]
        assert memory.records(project="mint")[0]["id"] == mint_id
        assert (await client.post(f"/v1/approvals/{token}", json={"approved": True})).is_success
        assert memory.records(project="mint") == []
        assert {row["id"] for row in memory.records(project="spruce")} == {spruce_id, mint_id}

    assert models_seen == ["fixture-chat:3b", "fixture-plan:4b"]
    for payload in payloads_seen:
        references = payload["messages"][1]
        assert references["role"] == "user"
        assert mint["text"] in references["content"]
        assert spruce["text"] not in references["content"]
    assert mint["text"] not in json.dumps(store.audit())
    assert spruce["text"] not in json.dumps(store.audit())


def test_preexisting_memory_keeps_its_vector_when_project_column_is_added(tmp_path):
    store = Store(tmp_path / "old.sqlite3")
    memory = Memory(store)
    vector = [1.0] + [0.0] * (DIMENSIONS - 1)
    record = memory.add(MemoryDraft(kind="preference", text="Prefer an early briefing."), vector)
    with memory.connect() as db:
        db.execute("DROP INDEX memories_project")
        db.execute("ALTER TABLE memories DROP COLUMN project")

    restored = Memory(store)
    assert restored.records()[0]["project"] is None
    assert restored.search(vector)[0]["id"] == record
