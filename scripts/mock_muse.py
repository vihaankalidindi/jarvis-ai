"""Run a disposable Muse sync against the real local HTTP endpoints."""

import argparse
import os
import socket
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from time import sleep
from uuid import UUID, uuid4

import httpx

from core.federation.broker import DataBroker, render_wants
from core.federation.schemas import SPECS
from core.money import month_offset
from server.muse_store import BridgeStore
from server.muse_tasks import Outbox, TaskDraft
from server.storage import Store

SOURCE = "muse-mock"
TYPES = {"calendar_event", "job_posting", "note"}
PLANNING_TYPES = TYPES | {"task", "assignment", "news_item", "document", "idea", "email_summary"}
LAB_PROJECT = "Risk checklist pilot"
LAB_SUBJECT = "Cedar Workshop"
ORGANIZE_TYPES = {"calendar_event", "assignment", "grade", "contact_interaction"}


def organize_records(now: datetime) -> list[dict]:
    """Synthetic schedule and relationship snapshots for the Organizer demo."""
    class_start = (now + timedelta(days=1)).replace(hour=9, minute=0, second=0, microsecond=0)
    examples = [
        (
            "calendar_event",
            "class",
            {
                "title": "Risk class",
                "start": class_start.isoformat(),
                "end": (class_start + timedelta(minutes=90)).isoformat(),
                "location": "Sample Hall",
            },
        ),
        (
            "calendar_event",
            "fair",
            {
                "title": "Campus career fair",
                "start": (class_start + timedelta(days=2, hours=4)).isoformat(),
                "end": (class_start + timedelta(days=2, hours=6)).isoformat(),
            },
        ),
        (
            "assignment",
            "review",
            {
                "course": "Risk 101",
                "title": "Control review",
                "due_at": (class_start + timedelta(days=4)).isoformat(),
                "completed": False,
            },
        ),
        ("grade", "quiz", {"course": "Risk 101", "title": "Quiz", "score": "8", "maximum": "10"}),
        (
            "contact_interaction",
            "mentor",
            {
                "contact_label": "Sample Mentor",
                "channel": "meeting",
                "occurred_at": now.isoformat(),
                "summary": "Met at the campus career fair.",
            },
        ),
    ]
    return [
        {
            "id": str(uuid4()),
            "source": "muse",
            "type": kind,
            "domain": SPECS[kind].domain,
            "observed_at": now.isoformat(),
            "fetched_at": now.isoformat(),
            "confidence": 1,
            "provenance": {"app": "Mock Muse Organizer"},
            "dedupe_key": f"organize:{key}",
            "payload": payload,
        }
        for kind, key, payload in examples
    ]


def lab_records(now: datetime) -> list[dict]:
    recent = now - timedelta(minutes=20)
    previous = now - timedelta(days=now.weekday() + 2)
    article = {
        "title": f"{LAB_SUBJECT} shares a vendor risk checklist",
        "summary": "The sample bulletin describes a lightweight cybersecurity vendor review.",
        "url": "https://example.invalid/cedar/vendor-checklist",
        "published_at": recent.isoformat(),
    }
    claims = [
        {
            "kind": kind,
            "text": text,
            "title": title,
            "url": url,
            "published_on": recent.date().isoformat(),
        }
        for kind, text, title, url in (
            (
                "fact",
                "The workshop published a five-control checklist.",
                "Sample checklist",
                article["url"],
            ),
            (
                "estimate",
                "The pilot estimates two hours per vendor review.",
                "Pilot estimate",
                "https://example.invalid/cedar/pilot",
            ),
            (
                "opinion",
                "One reviewer preferred a shorter intake.",
                "Reviewer commentary",
                "https://example.invalid/cedar/comment",
            ),
        )
    ]
    records = [
        (
            "idea",
            "idea",
            {
                "title": LAB_PROJECT,
                "summary": "Test a small-business vendor risk review with one interview.",
            },
            now,
        ),
        (
            "revenue_entry",
            "income",
            {
                "title": "Checklist workshop",
                "account_label": LAB_PROJECT,
                "amount": "240",
                "currency": "USD",
                "date": (now - timedelta(days=35)).date().isoformat(),
            },
            now,
        ),
        (
            "expense_entry",
            "expense",
            {
                "title": "Pilot supplies",
                "account_label": LAB_PROJECT,
                "amount": "120",
                "currency": "USD",
                "date": now.date().isoformat(),
            },
            now,
        ),
        ("news_item", "news", article, recent),
        ("news_item", "news-copy", article, recent),
        (
            "news_item",
            "prior",
            {
                "title": f"{LAB_SUBJECT} opens a risk workshop",
                "summary": "The sample article introduces a vendor risk program.",
                "url": "https://example.invalid/cedar/workshop",
                "published_at": previous.isoformat(),
            },
            previous,
        ),
        (
            "job_posting",
            "role",
            {
                "title": "Risk analyst trainee",
                "organization": LAB_SUBJECT,
                "url": "https://example.invalid/cedar/risk-role",
                "summary": "A sample role in vendor risk and cybersecurity governance.",
            },
            now,
        ),
        ("research_note", "research", {"subject": LAB_SUBJECT, "claims": claims}, now),
    ]
    return [
        {
            "id": str(uuid4()),
            "source": "muse",
            "type": kind,
            "domain": SPECS[kind].domain,
            "observed_at": observed.isoformat(),
            "fetched_at": now.isoformat(),
            "confidence": 1.0,
            "provenance": {"app": "Mock Muse Lab"},
            "dedupe_key": "lab-demo:" + key,
            "payload": payload,
        }
        for kind, key, payload, observed in records
    ]


def money_records(now: datetime) -> list[dict]:
    month = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    day = min(now.day, 6)
    stamp = month.replace(day=day)
    quotes_at = now - timedelta(minutes=2)
    records = []

    def add(kind: str, key: str, payload: dict, observed: datetime = now) -> None:
        records.append(
            {
                "id": str(uuid4()),
                "source": "muse",
                "type": kind,
                "domain": SPECS[kind].domain,
                "observed_at": observed.isoformat(),
                "fetched_at": now.isoformat(),
                "confidence": 1,
                "provenance": {"app": "Mock Muse statements"},
                "dedupe_key": f"money-demo:{key}",
                "payload": {**payload, "currency": "USD"},
            }
        )

    for key, label, amount in (
        ("cash", "Everyday checking", "2450"),
        ("reserve", "Emergency savings", "850"),
        ("card", "Student card", "-225"),
    ):
        add("account_balance", key, {"account_label": label, "balance": amount})
    for key, description, amount, category, flow in (
        ("pay", "Sample payroll", "1800", "Pay", "income"),
        ("rent", "Campus apartment", "-690", "Housing", "expense"),
        ("groceries", "Neighborhood market", "-120", "Groceries", "expense"),
        ("refund", "Market return", "20", "Groceries", "refund"),
        ("transfer", "Transfer to savings", "-200", "Transfer", "transfer"),
        ("contribution", "Practice contribution", "150", "Investment contribution", "contribution"),
    ):
        add(
            "transaction",
            key,
            {
                "account_label": "Sample investing"
                if flow == "contribution"
                else "Everyday checking",
                "description": description,
                "amount": amount,
                "category": category,
                "flow": flow,
                "posted_at": stamp.isoformat(),
            },
            stamp,
        )
    for offset in (-2, -1, 0):
        earlier = month_offset(stamp.date(), offset).replace(day=day)
        posted = datetime.combine(earlier, stamp.time(), now.tzinfo)
        add(
            "transaction",
            f"music:{offset}",
            {
                "account_label": "Student card",
                "description": "Sample Music",
                "amount": "-14.50",
                "category": "Subscriptions",
                "posted_at": posted.isoformat(),
            },
            posted,
        )
    for symbol, quantity, value in (
        ("DEMOFUND", "2.5", None),
        ("DEMOINDEX", "4", "420"),
        ("DEMOUNPRICED", "1", None),
    ):
        add(
            "holding",
            symbol.lower(),
            {
                "account_label": "Sample investing",
                "symbol": symbol,
                "quantity": quantity,
                "value": value,
            },
        )
    add(
        "price_quote",
        "price",
        {"symbol": "DEMOFUND", "price": "200", "quoted_at": quotes_at.isoformat()},
        quotes_at,
    )
    return records


DEVELOPMENT_TYPES = {
    "job_posting",
    "application_status",
    "email_summary",
    "career_deadline",
    "note",
    "document",
    "assignment",
}
SAMPLE_COMPANY = "Cedar Workshop"
SAMPLE_ROLE = "Security Risk Intern"
SAMPLE_NOTES = """RTO: The target time to restore a service after an interruption.
RPO: The maximum acceptable amount of data loss measured in time.
Audit evidence: A record that supports a specific audit conclusion.
Least privilege: Limiting access to the permissions needed for an assigned job."""


def development_records(now: datetime) -> list[dict]:
    examples = {
        "job_posting": {
            "organization": SAMPLE_COMPANY,
            "title": SAMPLE_ROLE,
            "url": "https://example.invalid/careers/security-risk-intern",
            "location": "Hybrid",
            "due_at": (now + timedelta(days=5)).isoformat(),
            "summary": "Assist with risk assessment, audit evidence, and access review. Python helps automate reporting.",
        },
        "application_status": {
            "organization": SAMPLE_COMPANY,
            "title": SAMPLE_ROLE,
            "status": "applied",
            "updated_at": now.isoformat(),
        },
        "email_summary": {
            "subject": f"{SAMPLE_COMPANY} interview invitation",
            "sender_label": "Example recruiter",
            "summary": f"{SAMPLE_COMPANY} would like to schedule an interview for the {SAMPLE_ROLE} position.",
            "received_at": now.isoformat(),
        },
        "career_deadline": {
            "category": "scholarship",
            "organization": SAMPLE_COMPANY,
            "title": "Cybersecurity study grant",
            "due_at": (now + timedelta(days=3)).isoformat(),
            "url": "https://example.invalid/grants/security",
        },
        "note": {
            "title": "Practice restore lab",
            "text": "Document a restore of a disposable dataset. Measure recovery time and verify sample file integrity.",
        },
        "document": {"title": "Recovery fundamentals", "text": SAMPLE_NOTES, "format": "markdown"},
        "assignment": {
            "course": "Example security fundamentals",
            "title": "Submit the practice restore report",
            "due_at": (now + timedelta(days=2)).isoformat(),
            "completed": False,
        },
    }
    stamp = now.isoformat()
    return [
        {
            "id": str(uuid4()),
            "source": "muse",
            "type": kind,
            "domain": SPECS[kind].domain,
            "payload": payload,
            "observed_at": stamp,
            "fetched_at": stamp,
            "confidence": 1,
            "provenance": {"app": "Mock Muse"},
            "dedupe_key": f"development:{kind}",
        }
        for kind, payload in examples.items()
    ]


def planning_records(now: datetime) -> list[dict]:
    noon = now.replace(hour=12, minute=0, second=0, microsecond=0)
    due = now + timedelta(days=1)
    examples = [
        (
            "calendar_event",
            "workshop",
            {
                "title": "Workshop planning call",
                "start": noon.isoformat(),
                "end": (noon + timedelta(minutes=45)).isoformat(),
                "location": "Workshop room",
            },
        ),
        (
            "task",
            "exercise",
            {
                "title": "Finish the access review exercise",
                "details": "Check the practice accounts against the access list.",
                "due_at": now.isoformat(),
                "status": "open",
            },
        ),
        (
            "task",
            "reflection",
            {
                "title": "Study the risk scoring example",
                "details": "Try it on a fictional workshop budget.",
                "due_at": due.isoformat(),
                "status": "open",
            },
        ),
        ("task", "outline", {"title": "Outline the workshop recap", "status": "open"}),
        (
            "assignment",
            "worksheet",
            {
                "title": "Submit the risk worksheet",
                "course": "Example risk workshop",
                "due_at": due.isoformat(),
            },
        ),
        (
            "job_posting",
            "role",
            {
                "title": "Security operations co-op",
                "organization": "Example Workshop",
                "url": "https://example.invalid/jobs/security",
                "due_at": (now + timedelta(days=3)).isoformat(),
            },
        ),
        (
            "news_item",
            "bulletin",
            {
                "title": "Example advisory board updates cybersecurity guidance",
                "summary": "The fictional advisory board published a shorter checklist for small teams.",
                "url": "https://example.invalid/bulletin",
                "published_at": (now - timedelta(hours=1)).isoformat(),
            },
        ),
        (
            "note",
            "objective",
            {
                "title": "Complete four practice reviews",
                "text": "Goal: Complete four practice access reviews this quarter.",
            },
        ),
        (
            "idea",
            "template",
            {
                "title": "Checklist template",
                "summary": "Draft a reusable checklist for fictional workshop access reviews.",
            },
        ),
        (
            "document",
            "handbook",
            {
                "title": "Workshop handbook",
                "text": "The workshop uses a fictional access review worksheet and risk register.",
                "format": "markdown",
            },
        ),
        (
            "email_summary",
            "workshop",
            {
                "subject": "Workshop kit confirmation",
                "sender_label": "Example Workshop coordinator",
                "received_at": now.isoformat(),
                "summary": "The coordinator asks whether you will bring a printed worksheet.",
            },
        ),
    ]
    return [
        {
            "id": str(uuid4()),
            "source": "muse",
            "type": kind,
            "domain": SPECS[kind].domain,
            "payload": payload,
            "observed_at": now.isoformat(),
            "fetched_at": now.isoformat(),
            "confidence": 1,
            "provenance": {"app": "Mock Muse"},
            "dedupe_key": f"planning:{kind}:{key}",
        }
        for kind, key, payload in examples
    ]


async def sync_planning(client: httpx.AsyncClient, now: datetime) -> int:
    return await sync_records(client, planning_records(now))


async def sync_records(client: httpx.AsyncClient, examples: list[dict]) -> int:
    manifest = (await client.get("/muse/wants")).raise_for_status().json()
    wants = {item["type"] for item in manifest["wants"]}
    records = [record for record in examples if record["type"] in wants]
    if not records:
        return 0
    response = (await client.post("/ingest/batch", json={"records": records})).raise_for_status()
    results = response.json()["results"]
    if len(results) != len(records) or any(row["status"] != "accepted" for row in results):
        raise RuntimeError("The mock Muse sync rejected a fixture.")
    return len(results)


def sample(kind: str, key: str | None = None) -> dict:
    now = datetime.now(timezone.utc)
    payloads = {
        "calendar_event": {
            "title": "Build review",
            "start": (now + timedelta(hours=2)).isoformat(),
            "end": (now + timedelta(hours=3)).isoformat(),
        },
        "job_posting": {
            "title": "Software engineering internship",
            "organization": "Example Workshop",
            "url": "https://example.invalid/jobs/internship",
        },
        "note": {
            "title": "Sync sample",
            "text": "This record came from the local mock Muse client.",
        },
    }
    return {
        "id": str(uuid4()),
        "source": "muse",
        "type": kind,
        "domain": SPECS[kind].domain,
        "payload": payloads[kind],
        "observed_at": now.isoformat(),
        "fetched_at": now.isoformat(),
        "confidence": 1.0,
        "provenance": {"app": "Mock Muse"},
        "dedupe_key": key or "mock:" + kind,
    }


def sync(client: httpx.Client) -> tuple[list[dict], list[dict]]:
    manifest = client.get("/muse/wants")
    manifest.raise_for_status()
    wants = manifest.json()["wants"]
    records = [
        sample(item["type"], item["filters"].get("dedupe_key"))
        for item in wants
        if item["type"] in TYPES
    ]
    if not records:
        return records, []
    result = client.post("/ingest/batch", json={"records": records})
    result.raise_for_status()
    return records, result.json()["results"]


def demo(directory: Path, bridge: BridgeStore, token: str) -> None:
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
    env = {key: value for key, value in os.environ.items() if not key.startswith("JARVIS_")}
    config = directory / "jarvis.toml"
    config.write_text(
        f'port = {port}\ndata_dir = "{directory.as_posix()}"\nallow_free_cloud = false\n',
        encoding="utf-8",
    )
    env.update(
        JARVIS_CONFIG=str(config),
        JARVIS_MUSE="1",
        JARVIS_MUSE_DEV="1",
        JARVIS_MUSE_INBOX=str(directory / "inbox"),
        PYTHONDONTWRITEBYTECODE="1",
    )
    with (directory / "server.log").open("w+", encoding="utf-8") as log:
        server = subprocess.Popen([sys.executable, "-m", "server"], env=env, stdout=log, stderr=log)
        try:
            with httpx.Client(
                base_url=f"http://127.0.0.1:{port}",
                trust_env=False,
                headers={"Authorization": f"Bearer {token}"},
                timeout=3,
            ) as client:
                for _ in range(100):
                    try:
                        if client.get("/healthz").is_success:
                            break
                    except httpx.ConnectError:
                        if server.poll() is not None:
                            raise RuntimeError("The demo server stopped during startup.") from None
                        sleep(0.1)
                else:
                    raise RuntimeError("The demo server did not start.")
                records, results = sync(client)
                assert records and all(result["status"] == "accepted" for result in results)
                print(f"Mock Muse filled {len(records)} wants with synthetic data.")
                retry = client.post("/ingest/batch", json={"records": records}).json()
                assert all(result["status"] == "duplicate" for result in retry["results"])
                assert client.get("/muse/wants").json()["wants"] == []
                print("Retry was idempotent. The current records cleared their wants.")

                outbox = Outbox(bridge)
                task = outbox.draft(
                    "demo-owner",
                    TaskDraft(
                        source=SOURCE,
                        kind="fetch",
                        expected_type="note",
                        instructions="Return one synthetic note from the mock client.",
                    ),
                )
                assert client.get("/muse/tasks").json()["tasks"] == []
                outbox.decide("demo-owner", UUID(task), True)
                claim_id = str(uuid4())
                claim = client.post(f"/muse/tasks/{task}/claim", json={"claim_id": claim_id})
                claim.raise_for_status()
                written = client.post(
                    "/ingest", json=sample("note") | {"task_id": task, "claim_id": claim_id}
                )
                assert written.json()["status"] == "accepted"
                assert outbox.dashboard("demo-owner")[0]["status"] == "done"
                print(
                    "The mock could claim only the approved task and attached its synthetic result."
                )
        except Exception:
            log.seek(0)
            print(log.read()[-3500:], file=sys.stderr)
            raise
        finally:
            if server.poll() is None:
                server.terminate()
            server.wait(timeout=18)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--example-wants", action="store_true", help="Print the synthetic Markdown manifest."
    )
    args = parser.parse_args()
    with TemporaryDirectory(prefix="jarvis-mock-muse-") as temp:
        directory = Path(temp)
        key = os.urandom(32)
        with os.fdopen(
            os.open(directory / "muse.key", os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "wb"
        ) as file:
            file.write(key)
        bridge = BridgeStore(Store(directory / "jarvis.sqlite3"), key)
        token = bridge.issue(SOURCE, "muse", TYPES, {"note"}, tasks=True)
        if args.example_wants:
            print(render_wants(SOURCE, DataBroker(bridge).wants(frozenset(TYPES))), end="")
        else:
            demo(directory, bridge, token)


if __name__ == "__main__":
    main()
