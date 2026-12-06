import json
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from time import time
from uuid import uuid4
from zoneinfo import ZoneInfo

import httpx
import pytest

from core.config import BriefingSettings
from core.federation.broker import DataBroker
from core.federation.schemas import MONEY_TYPES
from core.money import Money, MoneyQuery, ProjectionInput, project
from core.money_plans import MoneyPlans, ReminderDraft, SavingsDraft, SavingsSave
from core.statements import StatementError, StatementUpload, statement_records
from scripts.mock_muse import money_records, sync_records
from server.api import create_app
from server.dashboard import DashboardSettings, publish_due
from server.dashboard_auth import STEP, totp
from server.dashboard_store import DashboardStore
from server.muse_store import BridgeError, BridgeStore
from server.storage import Store
from server.tools import Toolbox

NOW = datetime(2026, 12, 6, 15, tzinfo=timezone.utc)
ORIGIN = "http://127.0.0.1:8765"
DASH = "/v1/dashboard"
API = DASH + "/money"
SECRET = b"01234567890123456789"

CSV = """Date,Description,Debit,Credit,Category,Account Number
2026-12-01,Campus shift,,1000,Pay,98765432112345
2026-12-04,Groceries,80,,Food,98765432112345
2026-12-05,Transfer to savings,200,,Transfer,98765432112345
"""
OFX = """OFXHEADER:100
DATA:OFXSGML
VERSION:102
<OFX><CREDITCARDMSGSRSV1><CCSTMTTRNRS><CCSTMTRS>
<CURDEF>USD
<CCACCTFROM><ACCTID>98765432112345</CCACCTFROM>
<BANKTRANLIST>
<STMTTRN><TRNTYPE>DEBIT<DTPOSTED>20261204091500[-6:CST]<TRNAMT>-14.25<FITID>test-transaction
<NAME>Sample Music &amp; Audio
</STMTTRN>
</BANKTRANLIST><LEDGERBAL><BALAMT>225<DTASOF>20261205120000[-6:CST]</LEDGERBAL>
</CCSTMTRS></CCSTMTTRNRS></CREDITCARDMSGSRSV1></OFX>
"""


@pytest.fixture
def ledger(tmp_path):
    store = Store(tmp_path / "jarvis.sqlite3")
    clock = [NOW.timestamp()]
    bridge = BridgeStore(store, b"\x17" * 32, clock=lambda: clock[0])
    token = bridge.issue("muse-money-test", "muse", set(MONEY_TYPES), set())
    grant = bridge.authorize(token)
    return store, bridge, grant, clock


def test_balances_income_expenses_savings_rates_and_subscriptions(ledger):
    _, bridge, grant, _ = ledger
    assert all(item["status"] == "accepted" for item in bridge.ingest(grant, money_records(NOW)))
    report = Money(DataBroker(bridge)).report(MoneyQuery(), NOW, "UTC")
    assert report.balances.net_worth == 3075
    assert report.balances.assets == 3300
    assert report.balances.liabilities == 225
    assert report.cash.income == 1800
    assert report.cash.spending == Decimal("804.50")
    assert report.cash.net == Decimal("995.50")
    assert report.cash.savings_rate == Decimal("55.31")
    assert report.cash.net_contributions == 150
    assert report.cash.transfers == 1
    assert next(item for item in report.spending if item.category == "Groceries").amount == 100
    assert report.subscriptions[0].cadence == "monthly" and report.subscriptions[0].charges == 3
    assert report.trend[-2].spending == Decimal("14.50")
    assert report.cash.sources[0].name == "muse-money-test"
    assert report.investments.valued_total == 920
    assert report.investments.unpriced == 1
    assert report.investments.allocation[0].percentage == Decimal("54.35")
    assert report.investments.contributions.net == 150


def test_market_as_of_matters_even_after_recent_fetch(ledger):
    _, bridge, grant, clock = ledger
    examples = money_records(NOW)
    quote = next(item for item in examples if item["type"] == "price_quote")
    old = NOW - timedelta(days=1)
    quote["payload"]["quoted_at"] = old.isoformat()
    assert all(item["status"] == "accepted" for item in bridge.ingest(grant, examples))
    report = Money(DataBroker(bridge)).report(MoneyQuery(), NOW, "UTC")
    position = next(item for item in report.investments.positions if item.symbol == "DEMOFUND")
    assert position.quoted_at == old and position.quote_source.freshness == "stale"
    assert position.quote_source.age_seconds == 0
    assert any(
        item["type"] == "price_quote" and item["status"] == "stale"
        for item in DataBroker(bridge).wants(frozenset(MONEY_TYPES))
    )
    clock[0] += 21601
    later = NOW + timedelta(seconds=21601)
    report = Money(DataBroker(bridge)).report(MoneyQuery(), later, "UTC")
    assert report.balances.sources[0].freshness == "stale"
    assert report.balances.net_worth == 3075
    assert report.cash.net == Decimal("995.50")


def test_owned_activity_stays_in_its_currency_and_local_posting_month(ledger):
    _, bridge, grant, _ = ledger
    template = next(item for item in money_records(NOW) if item["type"] == "transaction")
    timestamp = "2026-12-01T02:30:00Z"
    payload = {**template["payload"], "currency": "CAD", "posted_at": timestamp, "amount": "100"}
    assert bridge.ingest(grant, [template | {"payload": payload}])[0]["status"] == "accepted"
    zone = ZoneInfo("America/Chicago")
    money = Money(DataBroker(bridge))
    november = money.report(
        MoneyQuery(currency="CAD", month="2026-11"), NOW.astimezone(zone), zone.key
    )
    december = money.report(
        MoneyQuery(currency="USD", month="2026-12"), NOW.astimezone(zone), zone.key
    )
    assert november.cash.income == 100 and november.currency == "CAD"
    assert november.trend[-1].transactions == 1 and november.balances.net_worth is None
    assert december.cash.transactions == 0 and december.cash.savings_rate is None


def test_cross_source_overlap_preserves_real_identical_line_items(ledger):
    _, bridge, grant, _ = ledger
    selected = next(item for item in money_records(NOW) if item["type"] == "transaction")
    duplicate = {**selected, "id": str(uuid4()), "dedupe_key": "repeat-pay-same-day"}
    assert all(item["status"] == "accepted" for item in bridge.ingest(grant, [selected, duplicate]))
    export = StatementUpload(
        format="csv",
        account_label="Everyday checking",
        content="Date,Description,Amount\n2026-12-06,Sample payroll,1800\n",
    )
    assert bridge.ingest_statement("local", statement_records(export, NOW))["accepted"] == 1
    report = Money(DataBroker(bridge)).report(MoneyQuery(), NOW, "UTC")
    assert report.cash.income == 3600 and report.cash.transactions == 2
    assert {item.source.name for item in report.activity} == {"statements", "muse-money-test"}


def test_statement_parser_preserves_signs_and_discards_identifiers():
    csv = statement_records(
        StatementUpload(format="csv", account_label="Checking", content=CSV), NOW
    )
    assert [item["payload"]["amount"] for item in csv] == ["1000", "-80", "-200"]
    ofx = statement_records(
        StatementUpload(format="ofx", account_label="Student card", content=OFX), NOW
    )
    assert len(ofx) == 2 and ofx[1]["payload"]["balance"] == "-225"
    assert ofx[0]["payload"]["description"] == "Sample Music & Audio"
    assert "98765432112345" not in json.dumps(csv + ofx)
    assert "test-transaction" not in json.dumps(ofx)


@pytest.mark.parametrize(
    ("content", "message"),
    [
        ('Date,Description,Amount\n2026-12-04,Sample,"1,50"', "signed decimal"),
        ("Date,Description,Amount\n2026-12-04,SSN 123-45-6789,10", "restricted data"),
        ("Date,Description,Amount\n2026-12-07,Future,10", "future date"),
        ("Date,Description,Amount,Account\n2026-12-04,Sample,10,987654321", "nickname"),
        ("Date,Date,Amount\n2026-12-04,Other,10", "one column"),
    ],
)
def test_bad_file_fails_without_echoing_financial_content(content, message):
    value = StatementUpload(format="csv", account_label="Checking", content=content)
    with pytest.raises(StatementError, match=message) as error:
        statement_records(value, NOW)
    assert "123-45-6789" not in str(error.value)


def test_offline_statement_batches_use_encryption_and_atomic_ingest(ledger):
    store, bridge, _, _ = ledger
    csv = "Date,Description,Amount\n" + "\n".join(
        f"2026-12-01,Import example number {index},-1" for index in range(650)
    )
    records = statement_records(
        StatementUpload(format="csv", account_label="Private test nickname", content=csv), NOW
    )
    bad = records[-1] | {"id": str(uuid4()), "domain": "other"}
    with pytest.raises(BridgeError, match="could not be saved"):
        bridge.ingest_statement("local", [records[0], bad])
    assert bridge.ingest_statement("local", records)["accepted"] == 650
    assert bridge.ingest_statement("local", records)["duplicate"] == 650
    report = Money(DataBroker(bridge)).report(MoneyQuery(), NOW, "UTC")
    assert report.cash.spending == 650 and report.cash.transactions == 650
    assert len(report.activity) == 100
    assert b"Private test nickname" not in store.path.read_bytes()


def test_projection_math_keeps_input_and_models_compounding():
    value = ProjectionInput(
        starting_value=1000,
        monthly_contribution=0,
        years=1,
        conservative=-5,
        expected=12,
        optimistic=20,
    )
    result = project(value, NOW)
    assert result.points[-1].conservative == Decimal("950.00")
    assert result.points[-1].expected == Decimal("1120.00")
    assert result.points[-1].optimistic == Decimal("1200.00")
    zero = project(
        value.model_copy(
            update={
                "years": 2,
                "monthly_contribution": Decimal(100),
                "conservative": Decimal(0),
                "expected": Decimal(0),
                "optimistic": Decimal(0),
            }
        ),
        NOW,
    )
    assert zero.points[-1].expected == zero.points[-1].paid_in == 3400


@pytest.mark.asyncio
async def test_goals_and_reminders_stay_encrypted_and_push_is_generic(ledger, monkeypatch):
    store, bridge, grant, _ = ledger
    bridge.ingest(grant, money_records(NOW))
    reports = Money(DataBroker(bridge)).report(MoneyQuery(), NOW, "UTC")
    plans = MoneyPlans(store, bridge.vault)
    goal = SavingsSave(
        id=uuid4(),
        goal=SavingsDraft(
            title="Private university reserve", target=1500, account_label="Emergency savings"
        ),
    )
    plans.save("local", goal, NOW)
    plans.save("local", goal, NOW)
    saved = plans.goals(reports.balances.accounts, "USD", NOW)[0]
    assert saved.progress == 850 and saved.source.name == "muse-money-test"
    assert saved.revision == 1
    zone = ZoneInfo("America/Chicago")
    first = datetime(2027, 1, 31, 9, tzinfo=zone)
    reminder = ReminderDraft(
        id=uuid4(),
        title="Confidential school reserve",
        category="contribution",
        first_at=first,
        frequency="monthly",
        occurrences=3,
        notes="Review the local statement.",
    )
    scheduled = plans.schedule("local", reminder, NOW.astimezone(zone))
    assert [item.day for item in scheduled.dates] == [31, 28, 31]
    assert all(item.hour == 9 for item in scheduled.dates)
    assert plans.schedule("local", reminder, NOW.astimezone(zone)) == scheduled
    with store.connect() as db:
        rows = db.execute("SELECT due,title,kind FROM alarms ORDER BY due").fetchall()
        assert len(rows) == 3
        assert all(
            row["title"] == "Money reminder" and row["kind"] == "money_review" for row in rows
        )
        db.execute("UPDATE alarms SET due=? WHERE due=?", (NOW.timestamp() - 1, rows[0]["due"]))
    texts = []

    def receive(request):
        texts.append(request.content.decode())
        return httpx.Response(200)

    monkeypatch.setattr("server.dashboard.time", lambda: NOW.timestamp())
    async with httpx.AsyncClient(transport=httpx.MockTransport(receive)) as client:
        await publish_due(DashboardStore(store), client, "http://127.0.0.1:2586/private")
    assert texts == ["Open Jarvis to review a private reminder."]
    plans.cancel("local", reminder.id, NOW)
    assert plans.reminders()[0].cancelled is True
    with store.connect() as db:
        assert db.execute("SELECT COUNT(*) FROM alarms").fetchone()[0] == 1
    assert b"Confidential school reserve" not in store.path.read_bytes()
    assert b"Private university reserve" not in store.path.read_bytes()
    assert "Private university reserve" not in json.dumps(store.audit())


@pytest.mark.asyncio
async def test_signed_in_statement_review_and_mock_muse(tmp_path):
    now = datetime.now(timezone.utc)
    clock = [now.timestamp()]
    (tmp_path / "assets").mkdir()
    (tmp_path / "icons").mkdir()
    store = Store(tmp_path / "jarvis.sqlite3")
    bridge = BridgeStore(store, b"\x19" * 32, clock=lambda: clock[0])
    token = bridge.issue("muse-money", "muse", set(MONEY_TYPES), set())
    toolbox = Toolbox(store)
    app = create_app(
        toolbox=toolbox,
        bridge=bridge,
        dashboard=DashboardSettings(tmp_path, SECRET),
        briefing_settings=BriefingSettings(timezone="UTC"),
        cloud_enabled=False,
    )
    transport = httpx.ASGITransport(app=app)
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=transport, base_url=ORIGIN, headers={"Origin": ORIGIN}
        ) as owner,
        httpx.AsyncClient(
            transport=transport, base_url=ORIGIN, headers={"Authorization": f"Bearer {token}"}
        ) as muse,
    ):
        assert (await muse.get(API)).status_code == 401
        assert (await muse.get("/muse/records?type=transaction")).status_code == 403
        assert await sync_records(muse, money_records(now)) == 16
        login = await owner.post(DASH + "/login", json={"code": totp(SECRET, int(time()) // STEP)})
        login.raise_for_status()
        report = (await owner.get(API)).raise_for_status().json()["report"]
        assert Decimal(report["balances"]["net_worth"]) == 3075
        payload = {
            "format": "csv",
            "account_label": "Local test account",
            "content": f"Date,Description,Amount\n{now.date()},Local fixture purchase,-8.25\n",
        }
        preview = (
            (await owner.post(API + "/import/preview", json=payload)).raise_for_status().json()
        )
        assert preview["counts"] == {"transaction": 1}
        assert "Local fixture purchase" not in json.dumps((await owner.get(API)).json())
        submission = {**payload, "approval": preview["approval"]}
        response = await owner.post(
            API + "/import/save",
            json=submission | {"content": payload["content"].replace("8.25", "80.25")},
        )
        assert response.status_code == 409
        assert (await owner.post(API + "/import/save", json=submission)).json()["accepted"] == 1
        assert (await owner.post(API + "/import/save", json=submission)).json()["duplicate"] == 1
        quote = {
            "format": "csv",
            "record_type": "price_quote",
            "content": f"Date,Symbol,Price\n{now.isoformat()},DEMOFUND,210\n",
        }
        preview = (await owner.post(API + "/import/preview", json=quote)).raise_for_status().json()
        assert preview["counts"] == {"price_quote": 1}
        response = await owner.post(
            API + "/import/save", json=quote | {"approval": preview["approval"]}
        )
        assert response.raise_for_status().json()["accepted"] == 1
        report = (await owner.get(API)).raise_for_status().json()["report"]
        assert Decimal(report["investments"]["valued_total"]) == 945
        clock[0] += 901
        assert (await owner.post(API + "/import/save", json=submission)).status_code == 409
        assert (await owner.post(API + "/transfer", json={})).status_code == 404
        assert (await owner.post(API + "/trade", json={})).status_code == 404
    assert (
        "scoped bridge"
        in toolbox.invoke("local", "imported_records", {"type": "transaction"})["text"]
    )
    assert "Local fixture purchase" not in json.dumps(store.audit())
    assert b"Local fixture purchase" not in store.path.read_bytes()
