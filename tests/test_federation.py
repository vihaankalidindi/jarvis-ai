import io
import json
from datetime import datetime, timezone
from uuid import uuid4

import pytest
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from core.federation.broker import DataBroker
from core.federation.policy import BridgePolicy
from core.federation.schemas import RecordFilter, SPECS
from server.muse_inbox import Inbox
from server.muse_store import BridgeError, BridgeStore
from server.storage import Store

NOW = 1_780_000_000.0
KEY = b"fixture bridge encryption key!!!"


def stamp(when):
    return datetime.fromtimestamp(when, timezone.utc).isoformat()


def envelope(kind="note", *, source="muse", key="sample", at=NOW, payload=None, **fields):
    return {
        "id": str(uuid4()),
        "source": source,
        "type": kind,
        "domain": SPECS[kind].domain,
        "payload": payload
        if payload is not None
        else {"title": "Workshop", "text": "Bring the mock kit."},
        "observed_at": stamp(at),
        "fetched_at": stamp(at),
        "confidence": 1.0,
        "provenance": {"app": "Synthetic source"},
        "dedupe_key": key,
        **fields,
    }


def setup(tmp_path, *, policy=None, writes=None, reads=None):
    now = [NOW]
    store = Store(tmp_path / "jarvis.sqlite3")
    bridge = BridgeStore(store, KEY, policy, clock=lambda: now[0])
    token = bridge.issue("muse-fixture", "muse", writes or {"note"}, reads or set())
    return bridge, bridge.authorize(token), now


def test_versions_are_idempotent_and_a_tombstone_does_not_resurrect(tmp_path):
    bridge, grant, now = setup(tmp_path)
    raw = envelope()
    assert bridge.ingest(grant, [raw, raw]) == [
        {"status": "accepted", "id": raw["id"]},
        {"status": "duplicate", "id": raw["id"]},
    ]
    now[0] += 2
    patch = envelope(
        at=now[0], payload={"text": "Pack it."}, operation="patch", supersedes=raw["id"]
    )
    assert bridge.ingest(grant, [patch])[0]["status"] == "accepted"
    current = DataBroker(bridge).read("note", RecordFilter())
    assert current[0]["payload"] == {"title": "Workshop", "text": "Pack it."}
    now[0] += 2
    deleted = envelope(at=now[0], operation="tombstone", payload={}, supersedes=patch["id"])
    assert bridge.ingest(grant, [deleted])[0]["status"] == "accepted"
    assert bridge.ingest(grant, [envelope(at=NOW)])[0]["status"] == "older"
    assert DataBroker(bridge).read("note", RecordFilter()) == []
    with bridge.store.connect() as db:
        original = db.execute(
            "SELECT provenance FROM bridge_receipts WHERE id=?", (raw["id"],)
        ).fetchone()
    assert bridge.vault.open(original["provenance"], f"receipt:{grant.name}:{raw['id']}") == raw[
        "provenance"
    ] | {
        "url": None,
        "account_label": None,
    }


def test_policy_prioritizes_financial_files_and_flags_conflicts_without_plaintext(tmp_path):
    bridge, grant, _ = setup(
        tmp_path,
        writes={"account_balance"},
        policy=BridgePolicy.model_validate({"records": {"account_balance": {"ttl_seconds": 60}}}),
    )
    fixture = {"account_label": "Synthetic ledger A", "balance": "100.25", "currency": "USD"}
    assert (
        bridge.ingest(grant, [envelope("account_balance", payload=fixture)])[0]["status"]
        == "accepted"
    )
    uploaded = envelope(
        "account_balance", source="file", at=NOW - 64, payload={**fixture, "balance": "122.33"}
    )
    assert bridge.ingest(bridge.source("inbox"), [uploaded])[0]["status"] == "accepted"
    chosen = DataBroker(bridge).read("account_balance", RecordFilter())[0]
    assert chosen["payload"]["balance"] == "122.33"
    assert chosen["conflict"] is True
    assert chosen["source_id"] == "inbox"
    assert chosen["freshness"] == "stale"
    assert chosen["age_seconds"] == 64
    for path in tmp_path.glob("jarvis.sqlite3*"):
        assert b"Synthetic ledger A" not in path.read_bytes()
    with pytest.raises(ValueError, match="encryption key"):
        BridgeStore(bridge.store, b"\x00" * 32)


def test_wants_are_targeted_and_a_connector_waits_for_the_grace_period(tmp_path):
    policy = BridgePolicy.model_validate(
        {
            "records": {
                "note": {"ttl_seconds": 40, "grace_seconds": 25, "allow_direct": True},
            }
        }
    )
    bridge, grant, now = setup(tmp_path, policy=policy)
    raw = envelope(key="note:workshop")
    bridge.ingest(grant, [raw])
    observed = []

    def pull(filters):
        observed.append(filters.dedupe_key)
        bridge.ingest(
            bridge.source("direct"),
            [
                envelope(source="jarvis-pull", key="note:workshop", at=now[0]),
            ],
        )

    broker = DataBroker(bridge, {"note": pull})
    selection = RecordFilter(dedupe_key="note:workshop")
    now[0] += 35
    assert broker.read("note", selection, remember=True, direct=True)[0]["freshness"] == "aging"
    assert broker.wants(grant.writes) == []
    now[0] += 10
    assert broker.read("note", selection, remember=True, direct=True)[0]["freshness"] == "stale"
    wants = broker.wants(grant.writes, source=grant.name)
    assert wants[0]["filters"] == {"dedupe_key": "note:workshop"}
    assert wants[0]["max_age_seconds"] == 40
    assert not observed
    now[0] += 25
    assert broker.read("note", selection, remember=True, direct=True)[0]["freshness"] == "fresh"
    assert broker.wants(grant.writes, source=grant.name) == []
    assert observed == ["note:workshop"]


def test_private_query_and_other_source_keys_do_not_leak_in_wants(tmp_path):
    bridge, grant, _ = setup(tmp_path)
    stale = envelope(source="manual", key="private:other-source", ttl_seconds=1, at=NOW - 15)
    bridge.ingest(bridge.source("manual"), [stale])
    broker = DataBroker(bridge)
    broker.read("note", RecordFilter(keywords=["private prompt metadata"]), remember=True)
    data = json.dumps(broker.wants(grant.writes, source=grant.name))
    assert "private prompt metadata" not in data
    assert "private:other-source" not in data


def test_each_expiry_has_its_own_manifest_generation(tmp_path):
    bridge, grant, now = setup(tmp_path)
    broker = DataBroker(bridge)
    bridge.ingest(grant, [envelope(ttl_seconds=5)])
    now[0] += 10
    stale = broker.wants(grant.writes, source=grant.name)[0]
    bridge.ingest(grant, [envelope(ttl_seconds=5, at=now[0])])
    assert broker.wants(grant.writes, source=grant.name) == []
    now[0] += 10
    next_stale = broker.wants(grant.writes, source=grant.name)[0]
    assert next_stale["id"] == stale["id"]
    assert next_stale["stale_since"] > stale["stale_since"]


def test_sensitive_records_are_redacted_from_audit_and_pause_on_repeated_drift(tmp_path):
    bridge, grant, now = setup(tmp_path, policy=BridgePolicy(max_window_invalid=2))
    private = "password: fixture-value-should-never-be-stored"
    item = envelope(payload={"title": "Fixture", "text": private})
    assert bridge.ingest(grant, [item])[0]["reason"] == "sensitive_data"
    assert (
        bridge.ingest(grant, [envelope(payload={"title": "Incomplete schema"})])[0]["reason"]
        == "invalid_record"
    )
    assert bridge.source(grant.name).paused == "invalid_record"
    with pytest.raises(BridgeError, match="paused"):
        bridge.ingest(grant, [envelope()])
    assert "fixture-value" not in json.dumps(bridge.quarantine())
    assert "fixture-value" not in json.dumps(bridge.store.audit())
    assert DataBroker(bridge).read("note", RecordFilter()) == []
    now[0] += 1
    bridge.resume(grant.name, "local")
    assert bridge.ingest(grant, [envelope(at=now[0])])[0]["status"] == "accepted"


def test_structured_uuid_is_valid_but_card_number_inside_text_is_quarantined(tmp_path):
    bridge, grant, _ = setup(tmp_path)
    identity = "41111111-1111-1111-abcd-fedcbafedcba"
    valid = envelope(id=identity)
    restricted = envelope(payload={"title": "Fixture", "text": "Test card 4111 1111 1111 1111"})
    results = bridge.ingest(grant, [valid, restricted])
    assert results[0]["status"] == "accepted"
    assert results[1]["reason"] == "sensitive_data"


def test_volume_spike_pauses_source_until_review(tmp_path):
    bridge, grant, now = setup(tmp_path, policy=BridgePolicy(max_window_records=20))
    results = bridge.ingest(grant, [envelope(key=f"note:{index}") for index in range(20)])
    assert all(result["status"] == "accepted" for result in results)
    assert bridge.ingest(grant, [envelope()])[0]["reason"] == "volume_spike"
    assert bridge.source(grant.name).paused == "volume_spike"
    now[0] += 1
    bridge.resume(grant.name, "local")
    assert bridge.ingest(grant, [envelope(at=now[0])])[0]["status"] == "accepted"


def test_changed_replay_pauses_source_and_rotation_revokes_the_old_token(tmp_path):
    bridge, grant, _ = setup(tmp_path)
    original = envelope()
    bridge.ingest(grant, [original])
    changed = {**original, "payload": {"title": "Different", "text": "Changed the original event."}}
    assert bridge.ingest(grant, [changed])[0]["reason"] == "replay_changed"
    new_token = bridge.rotate(grant.name)
    assert bridge.authorize(new_token).paused == "replay_changed"
    with pytest.raises(BridgeError, match="revoked"):
        bridge.ingest(grant, [envelope()])
    assert DataBroker(bridge).read("note", RecordFilter())[0]["payload"]["title"] == "Workshop"


def test_impossible_prices_pause_source(tmp_path):
    bridge, grant, _ = setup(tmp_path, writes={"price_quote"})
    price = {"symbol": "EXAMPLE", "price": "-1", "currency": "USD", "quoted_at": stamp(NOW)}
    assert (
        bridge.ingest(grant, [envelope("price_quote", payload=price)])[0]["reason"]
        == "impossible_value"
    )
    assert bridge.source(grant.name).paused == "impossible_value"


def sample_pdf():
    writer = PdfWriter()
    page = writer.add_blank_page(width=300, height=120)
    page[NameObject("/Resources")] = DictionaryObject(
        {
            NameObject("/Font"): DictionaryObject(
                {
                    NameObject("/F1"): DictionaryObject(
                        {
                            NameObject("/Type"): NameObject("/Font"),
                            NameObject("/Subtype"): NameObject("/Type1"),
                            NameObject("/BaseFont"): NameObject("/Helvetica"),
                        }
                    )
                }
            ),
        }
    )
    content = DecodedStreamObject()
    content.set_data(b"BT /F1 16 Tf 12 70 Td (Synthetic workshop handout) Tj ET")
    page[NameObject("/Contents")] = writer._add_object(content)
    output = io.BytesIO()
    writer.write(output)
    return output.getvalue()


def test_watched_inbox_extracts_files_and_quarantines_restricted_content(tmp_path):
    bridge, _, now = setup(tmp_path)
    inbox = Inbox(tmp_path / "inbox", bridge, settle_seconds=0)
    (inbox.directory / "handout.pdf").write_bytes(sample_pdf())
    (inbox.directory / "overview.md").write_text("# The mock workshop", encoding="utf-8")
    (inbox.directory / "notes.csv").write_text(
        "type,dedupe_key,title,text\nnote,workshop:csv,Workshop,Synthetic notes\n",
        encoding="utf-8",
    )
    (inbox.directory / "notes.json").write_text(
        json.dumps(envelope(key="workshop:json", at=now[0])), encoding="utf-8"
    )
    rejected = inbox.directory / "private-fixture.md"
    rejected.write_text("account number 123456789", encoding="utf-8")
    external = tmp_path / "outside.md"
    external.write_text("Outside the inbox", encoding="utf-8")
    (inbox.directory / "external.md").symlink_to(external)
    inbox.scan()
    inbox.scan()
    assert len(list(inbox.processed.iterdir())) == 4
    assert rejected.exists()
    assert len(bridge.quarantine()) == 1
    receipt = next(inbox.rejected.iterdir()).read_text()
    assert "sensitive_data" in receipt
    assert "123456789" not in receipt
    docs = DataBroker(bridge).read("document", RecordFilter())
    assert {record["payload"]["format"] for record in docs} == {"pdf", "markdown"}
    assert any("Synthetic workshop handout" in record["payload"]["text"] for record in docs)
    assert len(DataBroker(bridge).read("note", RecordFilter())) == 2
