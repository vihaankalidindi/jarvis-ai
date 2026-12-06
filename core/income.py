"""Score income ideas, track evidence, and total a local project ledger."""

from collections import defaultdict
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import Field, model_validator

from .development import DevelopmentError, Snapshot, snapshots
from .federation.broker import DataBroker
from .federation.schemas import (
    Contract,
    Currency,
    Idea,
    Label,
    LedgerEntry,
    Nonnegative,
    RecordFilter,
    Summary,
)
from .federation.source import Source
from .lab_store import LabRecord, LabStore
from .money import ZERO, folded

INCOME_TYPES = ("idea", "revenue_entry", "expense_entry")
LedgerKind = Literal["income", "expense", "hours"]
Score = Annotated[int, Field(strict=True, ge=1, le=5)]
RUBRIC = {
    "market": 20,
    "advantage": 20,
    "speed": 15,
    "cost": 15,
    "risk": 10,
    "career": 20,
}


class Rubric(Contract):
    market: Score
    advantage: Score
    speed: Score
    cost: Score
    risk: Score
    career: Score

    def total(self) -> int:
        ratings: dict[str, int] = self.model_dump()
        return sum(ratings[key] * weight for key, weight in RUBRIC.items()) // 5


class IncomeProject(Contract):
    title: Label
    summary: Summary
    stage: Literal["idea", "testing", "active", "paused", "closed"] = "idea"
    scores: Rubric | None = None
    reserve: Nonnegative | None = None
    currency: Currency = "USD"
    ledger_label: Label | None = None


class Experiment(Contract):
    title: Label
    hypothesis: Summary
    cheapest_test: Summary
    metric: Summary
    cost_limit: Nonnegative | None = None
    time_limit_hours: Nonnegative | None = None
    due_on: date | None = None
    result: Summary | None = None
    decision: Literal["pending", "kill", "pivot", "scale"] = "pending"

    @model_validator(mode="after")
    def requires_evidence(self) -> Self:
        if self.decision != "pending" and not self.result:
            raise ValueError("Record the observed result before choosing a decision.")
        return self


class LedgerDraft(Contract):
    title: Label
    kind: LedgerKind
    amount: Nonnegative
    day: date
    currency: Currency = "USD"

    @model_validator(mode="after")
    def positive(self) -> Self:
        if self.amount == 0:
            raise ValueError("Enter a positive amount or time.")
        return self


class Lead(Contract):
    name: Label
    organization: Label | None = None
    contact: Label | None = None
    stage: Literal["new", "contacted", "qualified", "customer", "closed"] = "new"
    follow_up: date | None = None
    notes: Summary | None = None


class Outreach(Contract):
    lead_id: UUID
    subject: Label
    body: Summary


class Entry(Contract):
    id: UUID
    revision: int | None = None
    value: LedgerDraft
    source: Source


class Revenue(Contract):
    income: Decimal
    expense: Decimal
    net: Decimal
    hours: Decimal
    effective_hourly: Decimal | None
    net_burn_30d: Decimal
    runway_months: Decimal | None
    count: int
    sources: list[Source]


class RankedProject(LabRecord[IncomeProject]):
    score: int | None


class LabOverview(Contract):
    day: date
    rubric: dict[str, int]
    projects: list[RankedProject]
    ideas: list[Snapshot[Idea]]


class ProjectView(Contract):
    project: RankedProject
    day: date
    revenue: Revenue
    ledger: list[Entry]
    experiments: list[LabRecord[Experiment]]
    leads: list[LabRecord[Lead]]
    drafts: list[LabRecord[Outreach]]


def ranked(record: LabRecord[IncomeProject]) -> RankedProject:
    return RankedProject(
        **record.model_dump(), score=record.value.scores.total() if record.value.scores else None
    )


def reconcile(entries: list[Entry]) -> list[Entry]:
    groups: dict[tuple[str, date, Decimal, str], dict[str, list[Entry]]] = defaultdict(
        lambda: defaultdict(list)
    )
    for entry in entries:
        value = entry.value
        key = (value.kind, value.day, value.amount, folded(value.title))
        groups[key][entry.source.name].append(entry)
    selected = []
    for sources in groups.values():
        ordered = sorted(
            sources.values(),
            key=lambda group: (
                group[0].revision is None,
                not group[0].source.current,
                -len(group),
                -group[0].source.fetched_at.timestamp(),
            ),
        )
        copies: list[Entry] = []
        for group in ordered:
            copies.extend(group[len(copies) :])
        selected.extend(copies)
    return sorted(
        selected, key=lambda entry: (entry.value.day, entry.source.fetched_at), reverse=True
    )


def revenue(entries: list[Entry], reserve: Decimal | None, today: date) -> Revenue:
    totals = {"income": ZERO, "expense": ZERO, "hours": ZERO}
    recent = {"income": ZERO, "expense": ZERO, "hours": ZERO}
    sources: dict[str, Source] = {}
    for entry in entries:
        value = entry.value
        totals[value.kind] += value.amount
        if value.day > today - timedelta(days=30):
            recent[value.kind] += value.amount
        if entry.source.name not in sources or (
            sources[entry.source.name].current and not entry.source.current
        ):
            sources[entry.source.name] = entry.source
    net = totals["income"] - totals["expense"]
    hourly = net / totals["hours"] if totals["hours"] else None
    burn = max(ZERO, recent["expense"] - recent["income"])
    runway = reserve / burn if reserve is not None and burn else None
    display = Decimal("0.01")
    return Revenue(
        income=totals["income"],
        expense=totals["expense"],
        net=net,
        hours=totals["hours"],
        effective_hourly=hourly.quantize(display) if hourly is not None else None,
        net_burn_30d=burn,
        runway_months=runway.quantize(display) if runway is not None else None,
        count=len(entries),
        sources=list(sources.values()),
    )


class IncomeLab:
    def __init__(self, rows: LabStore, broker: DataBroker):
        self.rows = rows
        self.broker = broker

    def overview(self, now: datetime) -> LabOverview:
        projects = [ranked(row) for row in self.rows.records("project", IncomeProject, now)]
        projects.sort(key=lambda row: (-(row.score or 0), row.value.title.casefold()))
        titles = {folded(row.value.title) for row in projects}
        ideas = snapshots(self.broker, "idea", Idea, remember=True)
        return LabOverview(
            day=now.date(),
            rubric=RUBRIC,
            projects=projects,
            ideas=[item for item in ideas if folded(item.payload.title) not in titles][:30],
        )

    def project(self, identifier: UUID, now: datetime) -> RankedProject:
        for row in self.rows.records("project", IncomeProject, now):
            if row.id == identifier:
                return ranked(row)
        raise DevelopmentError("This income project is unavailable.")

    def detail(self, identifier: UUID, now: datetime) -> ProjectView:
        project = self.project(identifier, now)
        today = now.date()
        currency = project.value.currency
        local = self.rows.records("ledger", LedgerDraft, now, identifier)
        entries = [
            Entry(id=row.id, revision=row.revision, value=row.value, source=row.source)
            for row in local
            if row.value.currency == currency and row.value.day <= today
        ]
        label = folded(project.value.ledger_label or project.value.title)
        pairs: tuple[tuple[str, LedgerKind], ...] = (
            ("revenue_entry", "income"),
            ("expense_entry", "expense"),
        )
        for record_type, kind in pairs:
            records = self.broker.read(
                record_type, RecordFilter(), limit=None, all_candidates=True, remember=True
            )
            for record in records:
                value = LedgerEntry.model_validate(record["payload"])
                if (
                    folded(value.account_label or "") == label
                    and value.currency == currency
                    and value.date <= today
                    and value.amount > 0
                ):
                    entries.append(
                        Entry(
                            id=record["id"],
                            source=Source.imported(record),
                            value=LedgerDraft(
                                title=value.title,
                                kind=kind,
                                day=value.date,
                                amount=value.amount,
                                currency=currency,
                            ),
                        )
                    )
        entries = reconcile(entries)
        return ProjectView(
            project=project,
            day=today,
            revenue=revenue(entries, project.value.reserve, today),
            ledger=entries[:100],
            experiments=self.rows.records("experiment", Experiment, now, identifier),
            leads=self.rows.records("lead", Lead, now, identifier),
            drafts=self.rows.records("outreach", Outreach, now, identifier),
        )
