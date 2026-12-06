"""Use brokered source snapshots for briefings, watchlists, and research."""

import re
from datetime import date, datetime, timedelta
from typing import Annotated, Any, Literal
from urllib.parse import urlsplit

from pydantic import AwareDatetime, Field, StrictBool

from .config import BriefingSettings
from .federation.broker import DataBroker
from .federation.privacy import check_sensitive
from .federation.schemas import (
    Contract,
    JobPosting,
    Label,
    NewsItem,
    RecordFilter,
    ResearchNote,
    Summary,
)
from .federation.source import Source
from .goals import period
from .lab_store import LabRecord, LabStore
from .money import folded

INTELLIGENCE_TYPES = ("news_item", "job_posting", "research_note")
WatchKind = Literal["company", "role", "topic", "industry"]
EvidenceKind = Literal["fact", "report", "estimate", "opinion"]


class Watch(Contract):
    kind: WatchKind
    term: Label
    active: StrictBool = True


class News(Contract):
    title: str
    summary: str
    published_at: AwareDatetime
    source: Source


class Signal(Contract):
    title: str
    kind: Literal["news", "role"]
    on: date
    source: Source


class Trend(Contract):
    watch: LabRecord[Watch]
    current_count: int
    previous_count: int
    signals: list[Signal]


class IntelligenceReport(Contract):
    week_start: date
    previous_start: date
    through: date
    timezone: str
    digest: list[News]
    watchlist: list[LabRecord[Watch]]
    trends: list[Trend]


class ResearchSubject(Contract):
    subject: Label
    focus: Literal["company", "market", "technology"]


class Research(ResearchSubject):
    synthesize: StrictBool = False


class Evidence(Contract):
    number: int
    kind: EvidenceKind
    title: str
    statement: str
    published_on: date
    source: Source


class Interpretation(Contract):
    text: Summary
    references: Annotated[list[int], Field(min_length=1, max_length=6)]


class Synthesis(Contract):
    interpretations: Annotated[list[Interpretation], Field(min_length=1, max_length=5)]


class Dossier(Contract):
    subject: Label
    focus: str
    evidence: list[Evidence]
    questions: list[str]
    analysis: list[Interpretation] = Field(default_factory=list)
    analysis_status: Literal["evidence", "local", "unavailable"] = "evidence"


def watch_terms(lab: LabStore | None, now: datetime) -> tuple[str, ...]:
    if lab is None:
        return ()
    return tuple(row.value.term for row in lab.records("watch", Watch, now) if row.value.active)


def words(value: str) -> set[str]:
    return set(re.findall(r"[^\W_]+", value.casefold()))


def matches(term: str, text: str) -> bool:
    terms = words(term)
    return bool(terms) and terms.issubset(words(text))


def url_key(url: str) -> tuple[str, str]:
    path = urlsplit(url)
    return path.netloc.casefold(), path.path.rstrip("/")


def distinct_news(records: list[dict[str, Any]], now: datetime) -> list[News]:
    unique: dict[tuple[str, str], News] = {}
    for row in records:
        payload = NewsItem.model_validate(row["payload"])
        if payload.published_at > now:
            continue
        item = News(
            title=payload.title,
            summary=payload.summary,
            published_at=payload.published_at,
            source=Source.imported(row).model_copy(update={"url": payload.url}),
        )
        key = url_key(payload.url)
        previous = unique.get(key)
        if previous is None or (item.source.current, item.source.fetched_at) > (
            previous.source.current,
            previous.source.fetched_at,
        ):
            unique[key] = item
    return list(unique.values())


def digest(
    news: list[News], now: datetime, topics: tuple[str, ...], watched: tuple[str, ...]
) -> list[News]:
    def rank(item: News) -> tuple[bool, int, int, float]:
        text = item.title + " " + item.summary
        return (
            not item.source.current,
            -sum(matches(term, text) for term in watched),
            -sum(matches(term, text) for term in topics),
            -item.published_at.timestamp(),
        )

    recent = [item for item in news if now - timedelta(days=3) <= item.published_at <= now]
    return sorted(recent, key=rank)[:5]


class Intelligence:
    def __init__(self, rows: LabStore, broker: DataBroker, settings: BriefingSettings):
        self.rows = rows
        self.broker = broker
        self.settings = settings

    def news(self, now: datetime) -> list[News]:
        return distinct_news(
            self.broker.read("news_item", RecordFilter(), limit=600, remember=True), now
        )

    def roles(self, now: datetime) -> list[tuple[JobPosting, Source]]:
        roles: dict[tuple[str, str], tuple[JobPosting, Source]] = {}
        for row in self.broker.read("job_posting", RecordFilter(), limit=600, remember=True):
            posting = JobPosting.model_validate(row["payload"])
            source = Source.imported(row).model_copy(update={"url": posting.url})
            if source.observed_at > now:
                continue
            key = url_key(posting.url)
            previous = roles.get(key)
            if previous is None or (source.current, source.fetched_at) > (
                previous[1].current,
                previous[1].fetched_at,
            ):
                roles[key] = (posting, source)
        return list(roles.values())

    def overview(self, now: datetime) -> IntelligenceReport:
        local = now.astimezone(self.settings.zone_info)
        start, _ = period(local.date(), "week")
        previous = start - timedelta(days=7)
        watchlist = self.rows.records("watch", Watch, now)
        active = [row for row in watchlist if row.value.active]
        news = self.news(now)
        signals = [
            (
                item.title + " " + item.summary,
                Signal(
                    title=item.title,
                    kind="news",
                    on=item.published_at.astimezone(local.tzinfo).date(),
                    source=item.source,
                ),
            )
            for item in news
        ]
        if any(row.value.kind in ("company", "role", "industry") for row in active):
            signals += [
                (
                    " ".join((posting.title, posting.organization, posting.summary or "")),
                    Signal(
                        title=f"{posting.title} at {posting.organization}",
                        kind="role",
                        on=source.observed_at.astimezone(local.tzinfo).date(),
                        source=source,
                    ),
                )
                for posting, source in self.roles(now)
            ]
        trends = []
        for row in active:
            linked = [
                signal
                for text, signal in signals
                if previous <= signal.on <= local.date()
                and (signal.kind == "news" or row.value.kind != "topic")
                and matches(row.value.term, text)
            ]
            linked.sort(key=lambda signal: (signal.on, signal.source.current), reverse=True)
            trends.append(
                Trend(
                    watch=row,
                    current_count=sum(item.on >= start for item in linked),
                    previous_count=sum(item.on < start for item in linked),
                    signals=linked[:12],
                )
            )
        return IntelligenceReport(
            week_start=start,
            previous_start=previous,
            through=local.date(),
            timezone=self.settings.timezone,
            digest=digest(news, now, self.settings.topics, tuple(row.value.term for row in active)),
            watchlist=watchlist,
            trends=trends,
        )

    def research(self, request: Research, now: datetime) -> Dossier:
        check_sensitive(request.model_dump(mode="json"))
        evidence: list[Evidence] = []
        seen: set[tuple[EvidenceKind, str, str]] = set()

        def include(
            kind: EvidenceKind, title: str, statement: str, published: date, source: Source
        ) -> None:
            key = (kind, source.url or "", folded(statement))
            if len(evidence) >= 24 or key in seen:
                return
            seen.add(key)
            evidence.append(
                Evidence(
                    number=len(evidence) + 1,
                    kind=kind,
                    title=title,
                    statement=statement,
                    published_on=published,
                    source=source,
                )
            )

        records = self.broker.read("research_note", RecordFilter(), limit=200, remember=True)
        records.sort(key=lambda item: (not Source.imported(item).current, item["age_seconds"]))
        for row in records:
            note = ResearchNote.model_validate(row["payload"])
            if not matches(request.subject, note.subject):
                continue
            for claim in note.claims:
                if claim.published_on <= now.astimezone(self.settings.zone_info).date():
                    include(
                        claim.kind,
                        claim.title,
                        claim.text,
                        claim.published_on,
                        Source.imported(row).model_copy(update={"url": claim.url}),
                    )
        for item in sorted(self.news(now), key=lambda item: item.published_at, reverse=True):
            if matches(request.subject, item.title + " " + item.summary):
                include(
                    "report",
                    item.title,
                    item.summary,
                    item.published_at.astimezone(self.settings.zone_info).date(),
                    item.source,
                )
        if request.focus == "company":
            for posting, source in self.roles(now):
                if matches(request.subject, posting.organization):
                    include(
                        "report",
                        posting.title,
                        f"Listed role at {posting.organization}. {posting.summary or ''}".strip(),
                        source.observed_at.astimezone(self.settings.zone_info).date(),
                        source,
                    )
        questions = {
            "company": [
                "What do the latest company disclosures confirm?",
                "Which statements have independent corroboration?",
            ],
            "market": [
                "What period and population do any estimates cover?",
                "Do figures from different sources use comparable methods?",
            ],
            "technology": [
                "Which claims have been independently reproduced?",
                "What does the technical documentation say about limits and tradeoffs?",
            ],
        }
        return Dossier(
            subject=request.subject,
            focus=request.focus,
            evidence=evidence,
            questions=questions[request.focus],
        )
