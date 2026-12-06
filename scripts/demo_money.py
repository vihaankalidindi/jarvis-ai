"""Exercise the private Money workspace with sample statements and mock Muse."""

import asyncio
import csv
import io
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory
from time import time
from uuid import uuid4

import httpx

from core.federation.schemas import MONEY_TYPES
from scripts.mock_muse import money_records, sync_records
from server.api import create_app
from server.dashboard import DashboardSettings
from server.dashboard_auth import STEP, totp
from server.muse_store import BridgeStore
from server.storage import Store
from server.tools import Toolbox

ORIGIN = "http://127.0.0.1:8765"
DASH = "/v1/dashboard"
API = DASH + "/money"
SECRET = b"01234567890123456789"


def sample_csv(records: list[dict]) -> str:
    entries = [
        {
            "date": item["observed_at"],
            **{
                key: value
                for key, value in item["payload"].items()
                if key not in ("posted_at", "quoted_at")
            },
        }
        for item in records
    ]
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=sorted({key for entry in entries for key in entry}))
    writer.writeheader()
    writer.writerows(entries)
    return buffer.getvalue()


async def exercise(directory: Path, muse: bool) -> None:
    (directory / "assets").mkdir(parents=True)
    (directory / "icons").mkdir()
    store = Store(directory / "jarvis.sqlite3")
    bridge = BridgeStore(store, b"\x23" * 32)
    app = create_app(
        toolbox=Toolbox(store),
        bridge=bridge,
        dashboard=DashboardSettings(directory, SECRET),
        cloud_enabled=False,
    )
    now = datetime.now(timezone.utc)
    records = money_records(now)
    transport = httpx.ASGITransport(app=app)
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=transport, base_url=ORIGIN, headers={"Origin": ORIGIN}
        ) as owner,
    ):
        (
            await owner.post(DASH + "/login", json={"code": totp(SECRET, int(time()) // STEP)})
        ).raise_for_status()

        async def post(path: str, value: dict) -> dict:
            return (await owner.post(API + path, json=value)).raise_for_status().json()

        if muse:
            token = bridge.issue("muse-money-demo", "muse", set(MONEY_TYPES), set())
            async with httpx.AsyncClient(
                transport=transport,
                base_url=ORIGIN,
                headers={"Authorization": f"Bearer {token}"},
            ) as client:
                assert await sync_records(client, records) == len(records)
            print(f"Mock Muse delivered {len(records)} financial snapshots.")
        else:

            async def reviewed(upload: dict) -> dict:
                preview = await post("/import/preview", upload)
                return await post("/import/save", {**upload, "approval": preview["approval"]})

            stamp = now.strftime("%Y%m%d%H%M%S")
            reserve = {
                "format": "ofx",
                "account_label": "Emergency savings",
                "content": (
                    f"<OFX><BANKMSGSRSV1><STMTRS><CURDEF>USD<LEDGERBAL><BALAMT>850<DTASOF>{stamp}"
                    "</LEDGERBAL></STMTRS></BANKMSGSRSV1></OFX>"
                ),
            }
            assert (await reviewed(reserve))["accepted"] == 1
            for kind in MONEY_TYPES:
                batch = [
                    item
                    for item in records
                    if item["type"] == kind and item["dedupe_key"] != "money-demo:reserve"
                ]
                upload = {"format": "csv", "record_type": kind, "content": sample_csv(batch)}
                assert (await reviewed(upload))["accepted"] == len(batch)
                assert (await reviewed(upload))["duplicate"] == len(batch)
            print(
                "Reviewed and saved CSV and OFX statements. Exact reimports kept the same records."
            )

        workspace = (await owner.get(API)).raise_for_status().json()
        report = workspace["report"]
        assert Decimal(report["balances"]["net_worth"]) == 3075
        assert Decimal(report["cash"]["net"]) == Decimal("995.50")
        assert Decimal(report["investments"]["valued_total"]) == 920
        assert report["subscriptions"][0]["merchant"] == "Sample Music"
        print("  Sample net worth $3,075.00 · Cash flow $995.50 · Valued holdings $920.00")

        await post(
            "/goals",
            {
                "id": str(uuid4()),
                "goal": {
                    "title": "Sample reserve",
                    "target": "2000",
                    "account_label": "Emergency savings",
                },
            },
        )
        reminder = await post(
            "/reminders",
            {
                "id": str(uuid4()),
                "title": "Review the sample reserve",
                "category": "emergency_fund",
                "first_at": (now + timedelta(days=1)).isoformat(),
                "frequency": "monthly",
                "occurrences": 3,
            },
        )
        result = await post(
            "/projection",
            {
                "starting_value": "1000",
                "monthly_contribution": "100",
                "years": 1,
                "conservative": "0",
                "expected": "5",
                "optimistic": "7",
            },
        )
        assert len(reminder["dates"]) == 3 and Decimal(result["points"][1]["conservative"]) == 2200
        workspace = (await owner.get(API)).raise_for_status().json()
        assert Decimal(workspace["goals"][0]["progress"]) == 850
        print(
            "  Projected three scenarios, linked a savings goal, and queued three private reminders."
        )


async def main() -> None:
    with TemporaryDirectory(prefix="jarvis-money-demo-") as directory:
        root = Path(directory)
        await exercise(root / "files", muse=False)
        await exercise(root / "muse", muse=True)


if __name__ == "__main__":
    asyncio.run(main())
