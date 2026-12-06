"""Registry of supported records and their per-type policies."""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Annotated, Any, Literal
from urllib.parse import urlsplit
from uuid import UUID

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    StrictBool,
    StringConstraints,
    field_validator,
    model_validator,
)

Label = Annotated[
    str, StringConstraints(strict=True, strip_whitespace=True, min_length=1, max_length=240)
]
Summary = Annotated[
    str, StringConstraints(strict=True, strip_whitespace=True, min_length=1, max_length=4000)
]
Identifier = Annotated[
    str,
    StringConstraints(
        strict=True, min_length=1, max_length=128, pattern=r"^[A-Za-z0-9][A-Za-z0-9._:/-]*$"
    ),
]
SourceKind = Literal["muse", "manual", "jarvis-pull", "file"]
Amount = Annotated[Decimal, Field(max_digits=14, decimal_places=6)]
Nonnegative = Annotated[Decimal, Field(ge=0, max_digits=14, decimal_places=6)]
Currency = Annotated[str, StringConstraints(strict=True, pattern=r"^[A-Z]{3}$")]


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, allow_inf_nan=False)


def public_url(value: str | None) -> str | None:
    if value is None:
        return None
    if any(character.isspace() for character in value) or len(value) > 1000:
        raise ValueError("Use a plain source URL.")
    url = urlsplit(value)
    if (
        url.scheme not in ("http", "https")
        or not url.hostname
        or url.username is not None
        or url.query
        or url.fragment
    ):
        raise ValueError("Use a source URL without credentials, query, or fragment.")
    return value


class Provenance(Contract):
    app: Label
    url: Label | None = None
    account_label: Label | None = None

    _url = field_validator("url")(public_url)


class Envelope(Contract):
    id: UUID
    source: SourceKind
    type: Identifier
    domain: Identifier
    payload: dict[str, Any]
    observed_at: AwareDatetime
    fetched_at: AwareDatetime
    ttl_seconds: Annotated[int, Field(strict=True, ge=1, le=365 * 86400)] | None = None
    confidence: Annotated[float, Field(strict=True, ge=0, le=1)]
    provenance: Provenance
    supersedes: UUID | None = None
    dedupe_key: Identifier
    operation: Literal["upsert", "patch", "tombstone"] = "upsert"
    task_id: UUID | None = None
    claim_id: UUID | None = None

    @field_validator("observed_at", "fetched_at", mode="before")
    @classmethod
    def timestamp(cls, value: object) -> object:
        if not isinstance(value, str) or "T" not in value:
            raise ValueError("Use ISO 8601 timestamps with a time zone.")
        return value

    @model_validator(mode="after")
    def consistent(self) -> "Envelope":
        if self.observed_at > self.fetched_at:
            raise ValueError("Fetch time must follow observation time.")
        if self.operation == "tombstone" and self.payload:
            raise ValueError("A tombstone has an empty payload.")
        if (self.task_id is None) != (self.claim_id is None):
            raise ValueError("Task results require both the task and claim IDs.")
        if self.task_id is not None and self.operation != "upsert":
            raise ValueError("Task results provide a complete record.")
        return self


class CalendarEvent(Contract):
    title: Label
    start: AwareDatetime
    end: AwareDatetime
    location: Label | None = None

    @model_validator(mode="after")
    def time_range(self) -> "CalendarEvent":
        if self.end <= self.start:
            raise ValueError("The event end must follow its start.")
        return self


class EmailSummary(Contract):
    subject: Label
    sender_label: Label
    received_at: AwareDatetime
    summary: Summary


class JobPosting(Contract):
    title: Label
    organization: Label
    url: Label
    location: Label | None = None
    summary: Summary | None = None
    due_at: AwareDatetime | None = None

    _url = field_validator("url")(public_url)


class ApplicationStatus(Contract):
    title: Label
    organization: Label
    status: Literal["interested", "applied", "interviewing", "offer", "rejected", "withdrawn"]
    updated_at: AwareDatetime


class CareerDeadline(Contract):
    category: Literal["application", "scholarship", "career_fair", "recruiting_season"]
    title: Label
    organization: Label
    due_at: AwareDatetime
    url: Label

    _url = field_validator("url")(public_url)


class ContactInteraction(Contract):
    contact_label: Label
    channel: Literal["email", "message", "call", "meeting", "other"]
    occurred_at: AwareDatetime
    summary: Summary


CashFlowKind = Literal["income", "expense", "refund", "transfer", "contribution", "withdrawal"]
MONEY_TYPES = ("transaction", "account_balance", "holding", "price_quote")


class Transaction(Contract):
    account_label: Label
    posted_at: AwareDatetime
    description: Label
    amount: Amount
    currency: Currency
    category: Label | None = None
    flow: CashFlowKind | None = None

    @model_validator(mode="after")
    def signed_flow(self) -> "Transaction":
        if (self.flow in ("income", "refund") and self.amount < 0) or (
            self.flow == "expense" and self.amount > 0
        ):
            raise ValueError("Use positive income and refunds, and negative expenses.")
        return self


class AccountBalance(Contract):
    account_label: Label
    balance: Amount
    currency: Currency


class Holding(Contract):
    account_label: Label
    symbol: Identifier
    quantity: Nonnegative
    value: Nonnegative | None = None
    currency: Currency


class PriceQuote(Contract):
    symbol: Identifier
    price: Annotated[Decimal, Field(gt=0, max_digits=14, decimal_places=6)]
    currency: Currency
    quoted_at: AwareDatetime


class NewsItem(Contract):
    title: Label
    url: Label
    published_at: AwareDatetime
    summary: Summary

    _url = field_validator("url")(public_url)


class ResearchClaim(Contract):
    kind: Literal["fact", "estimate", "opinion"]
    text: Summary
    title: Label
    url: Label
    published_on: date

    _url = field_validator("url")(public_url)


class ResearchNote(Contract):
    subject: Label
    claims: Annotated[list[ResearchClaim], Field(min_length=1, max_length=12)]


class Assignment(Contract):
    course: Label
    title: Label
    due_at: AwareDatetime | None = None
    completed: StrictBool = False


class Grade(Contract):
    course: Label
    title: Label
    score: Nonnegative
    maximum: Annotated[Decimal, Field(gt=0, max_digits=14, decimal_places=6)]


class Note(Contract):
    title: Label
    text: Summary


class Document(Contract):
    title: Label
    text: Annotated[str, StringConstraints(strict=True, min_length=1, max_length=24_000)]
    format: Literal["markdown", "pdf", "image", "text"] = "text"


class Task(Contract):
    title: Label
    details: Summary | None = None
    due_at: AwareDatetime | None = None
    status: Literal["open", "done"] = "open"


class Idea(Contract):
    title: Label
    summary: Summary


class LedgerEntry(Contract):
    title: Label
    amount: Nonnegative
    currency: Currency
    date: date
    account_label: Label | None = None


class HealthMetric(Contract):
    name: Label
    value: Amount
    unit: Label
    measured_at: AwareDatetime


@dataclass(frozen=True)
class RecordSpec:
    schema: type[Contract]
    domain: str
    module: str
    ttl: int
    sensitive: bool = False
    financial: bool = False
    conflict_field: str | None = None


SPECS = {
    "calendar_event": RecordSpec(CalendarEvent, "calendar", "time", 900),
    "email_summary": RecordSpec(EmailSummary, "email", "career", 1800, sensitive=True),
    "job_posting": RecordSpec(JobPosting, "career", "career", 86400),
    "application_status": RecordSpec(ApplicationStatus, "career", "career", 21600, sensitive=True),
    "career_deadline": RecordSpec(CareerDeadline, "career", "career", 86400),
    "contact_interaction": RecordSpec(
        ContactInteraction, "network", "relationships", 86400, sensitive=True
    ),
    "transaction": RecordSpec(Transaction, "money", "money", 21600, True, True, "amount"),
    "account_balance": RecordSpec(AccountBalance, "money", "money", 21600, True, True, "balance"),
    "holding": RecordSpec(Holding, "money", "money", 21600, True, True, "quantity"),
    "price_quote": RecordSpec(PriceQuote, "market", "intelligence", 900, False, True, "price"),
    "news_item": RecordSpec(NewsItem, "market", "intelligence", 10800),
    "research_note": RecordSpec(ResearchNote, "market", "intelligence", 604800, sensitive=True),
    "assignment": RecordSpec(Assignment, "education", "skills", 21600),
    "grade": RecordSpec(Grade, "education", "skills", 43200, True, False, "score"),
    "note": RecordSpec(Note, "capture", "capture", 604800, sensitive=True),
    "document": RecordSpec(Document, "capture", "capture", 604800, sensitive=True),
    "task": RecordSpec(Task, "capture", "goals", 3600),
    "idea": RecordSpec(Idea, "income", "income", 604800),
    "revenue_entry": RecordSpec(LedgerEntry, "income", "income", 86400, True, True, "amount"),
    "expense_entry": RecordSpec(LedgerEntry, "income", "income", 86400, True, True, "amount"),
    "health_metric": RecordSpec(HealthMetric, "health", "goals", 86400, sensitive=True),
}


class RecordFilter(Contract):
    after: AwareDatetime | None = None
    before: AwareDatetime | None = None
    account_label: Label | None = None
    keywords: Annotated[list[Label], Field(max_length=8)] = Field(default_factory=list)
    dedupe_key: Identifier | None = None

    @model_validator(mode="after")
    def dates(self) -> "RecordFilter":
        if self.after is not None and self.before is not None and self.before < self.after:
            raise ValueError("The range must end after it starts.")
        return self
