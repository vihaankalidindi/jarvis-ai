"""Resolve local snapshots and ask sources only for missing or stale data."""

import hashlib
from collections.abc import Callable
from contextlib import AbstractContextManager
from datetime import datetime
from decimal import Decimal
from sqlite3 import Connection
from typing import Any, Protocol

from .policy import BridgePolicy, Status, WantedRule
from .privacy import Vault, canonical, check_sensitive
from .schemas import RecordFilter, SPECS


class Database(Protocol):
    def connect(self) -> AbstractContextManager[Connection]: ...


class Snapshots(Protocol):
    @property
    def store(self) -> Database: ...

    vault: Vault
    policy: BridgePolicy
    clock: Callable[[], float]

    def candidates(
        self,
        record_type: str,
        key: str | None,
        after: float | None,
        before: float | None,
        limit: int = 600,
    ) -> list[dict[str, Any]]: ...


def hash_key(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def freshness_time(kind: str, observed: float, fetched: float, payload: dict[str, Any]) -> float:
    if kind == "price_quote" and payload.get("quoted_at"):
        return min(fetched, datetime.fromisoformat(payload["quoted_at"]).timestamp())
    if kind in ("account_balance", "holding"):
        return min(fetched, observed)
    return fetched


class DataBroker:
    def __init__(
        self,
        snapshots: Snapshots,
        connectors: dict[str, Callable[[RecordFilter], None]] | None = None,
    ):
        self.snapshots = snapshots
        self.policy = snapshots.policy
        self.connectors = connectors or {}

    def resolve(
        self,
        record_type: str,
        filters: RecordFilter,
        *,
        limit: int | None = 20,
        all_candidates: bool = False,
    ) -> list[dict[str, Any]]:
        spec = SPECS[record_type]
        rule = self.policy.rule(record_type)
        order = self.policy.priority(record_type)
        prefer_fresh = rule.prefer_fresh if rule.prefer_fresh is not None else not spec.financial
        now = self.snapshots.clock()
        rows = self.snapshots.candidates(
            record_type,
            hash_key(filters.dedupe_key) if filters.dedupe_key else None,
            filters.after.timestamp() if filters.after else None,
            filters.before.timestamp() if filters.before else None,
            -1 if all_candidates else 600,
        )
        grouped: dict[str, list[dict[str, Any]]] = {}
        for row in rows:
            record = row["record"]
            payload = record["payload"]
            account = payload.get("account_label") or record["provenance"].get("account_label")
            if filters.account_label is not None and account != filters.account_label:
                continue
            searchable = str(payload).casefold()
            if any(term.casefold() not in searchable for term in filters.keywords):
                continue
            stamp = freshness_time(record_type, row["observed"], row["fetched"], payload)
            lifetime = record.get("ttl_seconds") or self.policy.ttl(record_type)
            row["freshness_at"] = stamp
            row["expires"] = min(row["expires"], stamp + lifetime)
            grouped.setdefault(row["key"], []).append(row)

        def rank(item: dict[str, Any]) -> tuple[bool, int, float, float]:
            source = item["kind"]
            priority = order.index(source) if source in order else len(order)
            return (
                prefer_fresh and item["expires"] <= now,
                priority,
                -item["observed"],
                -item["fetched"],
            )

        results: list[tuple[float, dict[str, Any]]] = []
        for candidates in grouped.values():
            winner = min(candidates, key=rank)
            status: Status = "fresh"
            lifetime = winner["expires"] - winner["freshness_at"]
            age = max(0, now - winner["fetched"])
            if winner["expires"] <= now:
                status = "stale"
            elif max(0, now - winner["freshness_at"]) >= lifetime * rule.aging_fraction:
                status = "aging"
            results.append(
                (
                    winner["observed"],
                    {
                        **winner["record"],
                        "source_id": winner["source_id"],
                        "freshness": status,
                        "age_seconds": int(age),
                        "expires_at": winner["expires"],
                        "conflict": conflicting(
                            winner, candidates, spec.conflict_field, rule.conflict_fraction
                        ),
                    },
                )
            )
        ordered = sorted(results, key=lambda item: item[0], reverse=True)
        return [record for _, record in ordered[:limit]]

    def read(
        self,
        record_type: str,
        filters: RecordFilter,
        *,
        limit: int | None = 20,
        all_candidates: bool = False,
        remember: bool = False,
        direct: bool = False,
    ) -> list[dict[str, Any]]:
        fields = filters.model_dump(mode="json", exclude_none=True, exclude_defaults=True)
        check_sensitive(fields)
        results = self.resolve(record_type, filters, limit=limit, all_candidates=all_candidates)
        if not remember:
            return results
        key = hash_key(f"{record_type}:{canonical(fields).decode()}")
        with self.snapshots.store.connect() as db:
            if results and all(record["freshness"] != "stale" for record in results):
                db.execute("DELETE FROM bridge_needs WHERE id=?", (key,))
                return results
            now = self.snapshots.clock()
            db.execute(
                "INSERT OR IGNORE INTO bridge_needs VALUES (?,?,?,?,NULL)",
                (key, record_type, self.snapshots.vault.seal(fields, f"need:{key}"), now),
            )
            rule = self.policy.rule(record_type)
            if not direct or not rule.allow_direct or record_type not in self.connectors:
                return results
            ready = db.execute(
                """
                UPDATE bridge_needs SET pulled=? WHERE id=? AND since<=?
                    AND (pulled IS NULL OR pulled<=?) RETURNING id
            """,
                (now, key, now - rule.grace_seconds, now - max(60, rule.grace_seconds)),
            ).fetchone()
        if ready:
            try:
                self.connectors[record_type](filters)
            except (OSError, TimeoutError):
                return results
            return self.resolve(record_type, filters, limit=limit, all_candidates=all_candidates)
        return results

    def wants(
        self,
        types: frozenset[str],
        *,
        source: str | None = None,
        readable: frozenset[str] = frozenset(),
    ) -> list[dict[str, Any]]:
        rules = [rule for rule in self.policy.wants if rule.type in types]
        configured = {rule.type for rule in rules}
        rules += [
            WantedRule(type=record_type, reason=f"Keep {SPECS[record_type].module} data current.")
            for record_type in sorted(types - configured)
        ]
        ordered_rules = [(rule, False) for rule in rules]
        with self.snapshots.store.connect() as db:
            for need in db.execute("SELECT * FROM bridge_needs ORDER BY since DESC LIMIT 50"):
                if need["type"] in types:
                    fields = self.snapshots.vault.open(need["filters"], f"need:{need['id']}")
                    ordered_rules.append(
                        (
                            WantedRule(
                                type=need["type"],
                                filters=RecordFilter.model_validate(fields),
                                reason="A recent Jarvis request needs current data.",
                                priority=90,
                            ),
                            True,
                        )
                    )
        output: dict[str, dict[str, Any]] = {}
        for rule, private in sorted(
            ordered_rules, key=lambda item: (-item[0].priority, item[0].type)
        ):
            base = rule.filters.model_dump(mode="json", exclude_none=True, exclude_defaults=True)
            if source is not None and private:
                base = {key: value for key, value in base.items() if key in ("after", "before")}
            records = self.resolve(rule.type, rule.filters, limit=40)
            requests: list[tuple[dict[str, Any], str, int | None]] = []
            if not records:
                requests.append((base, "missing", None))
            for record in records:
                if record["freshness"] == "stale":
                    filters = dict(base)
                    if record["source_id"] == source or rule.type in readable:
                        filters["dedupe_key"] = record["dedupe_key"]
                    requests.append((filters, "stale", int(record["expires_at"])))
            for filters, status, stale_since in requests:
                key = hash_key(f"{rule.type}:{canonical(filters).decode()}")[:24]
                output.setdefault(
                    key,
                    {
                        "id": key,
                        "type": rule.type,
                        "filters": filters,
                        "status": status,
                        "max_age_seconds": self.policy.ttl(rule.type),
                        "reason": rule.reason,
                        "priority": rule.priority,
                        "stale_since": stale_since,
                    },
                )
            if len(output) >= 50:
                break
        return list(output.values())[:50]


def conflicting(
    winner: dict[str, Any],
    candidates: list[dict[str, Any]],
    field: str | None,
    fraction: float,
) -> bool:
    original = winner["record"]["payload"]
    for other in candidates:
        if other is winner:
            continue
        candidate = other["record"]["payload"]
        if field is None:
            if winner["observed"] == other["observed"] and original != candidate:
                return True
        elif field in original and field in candidate:
            a, b = Decimal(str(original[field])), Decimal(str(candidate[field]))
            if abs(a - b) > max(abs(a), abs(b), Decimal("0.01")) * Decimal(str(fraction)):
                return True
    return False


def render_wants(source: str, wants: list[dict[str, Any]]) -> str:
    lines = ["# Muse wants", "", f"Source {source}", ""]
    if not wants:
        lines.append("All requested data is current.")
    for want in wants:
        filters = want["filters"]
        detail = ", ".join(f"{key}={value}" for key, value in filters.items())
        suffix = f" Filters {detail}." if detail else ""
        lines.append(
            f"- {want['type']} is {want['status']}. {want['reason']} "
            f"Maximum age {want['max_age_seconds']} seconds. Priority {want['priority']}.{suffix}"
        )
    return "\n".join(lines) + "\n"
