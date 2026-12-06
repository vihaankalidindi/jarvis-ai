"""Encrypted savings goals and private reminder schedules."""

from datetime import date, datetime
from decimal import Decimal
from sqlite3 import Row
from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import AwareDatetime, Field, StrictBool, model_validator

from .development import DevelopmentError, Revision, recorded
from .federation.broker import Database
from .federation.privacy import Vault, check_sensitive
from .federation.schemas import Contract, Currency, Label, Nonnegative, Summary
from .federation.source import Source
from .money import BalanceLine, ZERO, folded

Positive = Annotated[Decimal, Field(gt=0, max_digits=14, decimal_places=6)]
Frequency = Literal["once", "monthly", "quarterly", "yearly"]
ReminderKind = Literal["contribution", "tax", "account", "emergency_fund"]


class SavingsDraft(Contract):
    title: Label
    currency: Currency = "USD"
    target: Positive
    saved: Nonnegative | None = None
    account_label: Label | None = None
    due_on: date | None = None

    @model_validator(mode="after")
    def tracking_method(self) -> Self:
        if (self.saved is None) == (self.account_label is None):
            raise ValueError("Provide a saved amount or link one account.")
        return self


class SavingsSave(Contract):
    id: UUID
    revision: Revision = 0
    goal: SavingsDraft


class SavingsGoal(SavingsDraft):
    id: UUID
    revision: Revision
    progress: Decimal | None
    source: Source


class ReminderDraft(Contract):
    id: UUID
    title: Label
    category: ReminderKind
    first_at: AwareDatetime
    frequency: Frequency = "once"
    occurrences: Annotated[int, Field(strict=True, ge=1, le=24)] = 1
    notes: Summary | None = None

    @model_validator(mode="after")
    def valid_frequency(self) -> Self:
        if self.frequency == "once" and self.occurrences != 1:
            raise ValueError("A one-time reminder has one occurrence.")
        return self


class Reminder(ReminderDraft):
    dates: list[AwareDatetime]
    cancelled: StrictBool = False


class CancelReminder(Contract):
    confirmed: Literal[True]


def repeat_dates(value: ReminderDraft, now: datetime) -> list[datetime]:
    first = value.first_at.astimezone(now.tzinfo)
    if first <= now:
        raise DevelopmentError("Choose a future time for the reminder.")
    step = {"once": 0, "monthly": 1, "quarterly": 3, "yearly": 12}[value.frequency]
    results = []
    try:
        for index in range(value.occurrences):
            year, month = divmod(first.year * 12 + first.month - 1 + index * step, 12)
            day = first.day
            while True:
                try:
                    slot = first.replace(year=year, month=month + 1, day=day)
                    break
                except ValueError:
                    if day <= 28:
                        raise
                    day -= 1
            results.append(datetime.fromtimestamp(slot.timestamp(), now.tzinfo))
    except (ValueError, OverflowError, OSError) as exc:
        raise DevelopmentError("Choose a supported time range for the reminder.") from exc
    return results


class MoneyPlans:
    def __init__(self, store: Database, vault: Vault):
        self.store = store
        self.vault = vault
        with store.connect() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS money_plans (
                    id TEXT PRIMARY KEY, kind TEXT NOT NULL, revision INTEGER NOT NULL,
                    updated REAL NOT NULL, data BLOB NOT NULL
                );
                CREATE TABLE IF NOT EXISTS money_alerts (
                    plan_id TEXT NOT NULL, alarm_id INTEGER NOT NULL, PRIMARY KEY (plan_id, alarm_id)
                );
            """)

    @staticmethod
    def context(kind: str, identifier: str) -> str:
        return f"money-plan:{kind}:{identifier}"

    def open(self, row: Row) -> object:
        return self.vault.open(row["data"], self.context(row["kind"], row["id"]))

    def goals(self, balances: list[BalanceLine], currency: str, now: datetime) -> list[SavingsGoal]:
        accounts = {folded(item.account_label): item for item in balances}
        output = []
        with self.store.connect() as db:
            for row in db.execute(
                "SELECT * FROM money_plans WHERE kind='goal' ORDER BY updated DESC"
            ):
                value = SavingsDraft.model_validate(self.open(row))
                if value.currency != currency:
                    continue
                account = accounts.get(folded(value.account_label)) if value.account_label else None
                output.append(
                    SavingsGoal(
                        **value.model_dump(),
                        id=row["id"],
                        revision=row["revision"],
                        progress=max(ZERO, account.balance) if account else value.saved,
                        source=account.source if account else Source.local(row["updated"], now),
                    )
                )
        return output

    def save(self, owner: str, value: SavingsSave, now: datetime) -> None:
        identifier = str(value.id)
        fields = value.goal.model_dump(mode="json")
        check_sensitive(fields)
        sealed = self.vault.seal(fields, self.context("goal", identifier))
        with self.store.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            prior = db.execute("SELECT * FROM money_plans WHERE id=?", (identifier,)).fetchone()
            if prior is None and value.revision == 0:
                db.execute(
                    "INSERT INTO money_plans VALUES (?,'goal',1,?,?)",
                    (identifier, now.timestamp(), sealed),
                )
            elif prior is not None and prior["kind"] == "goal":
                if self.open(prior) == fields:
                    return
                if prior["revision"] != value.revision:
                    raise DevelopmentError("This savings goal changed. Refresh it before saving.")
                db.execute(
                    "UPDATE money_plans SET data=?,updated=?,revision=revision+1 WHERE id=?",
                    (sealed, now.timestamp(), identifier),
                )
            else:
                raise DevelopmentError("Refresh your savings goals before saving.")
            recorded(db, owner, "money_goal_saved", identifier)

    def reminders(self) -> list[Reminder]:
        with self.store.connect() as db:
            values = db.execute(
                "SELECT * FROM money_plans WHERE kind='reminder' ORDER BY updated DESC"
            )
            reminders = [Reminder.model_validate(self.open(row)) for row in values]
        return sorted(reminders, key=lambda item: (item.cancelled, item.first_at))

    def schedule(self, owner: str, value: ReminderDraft, now: datetime) -> Reminder:
        identifier = str(value.id)
        fields = value.model_dump(mode="json")
        check_sensitive(fields)
        with self.store.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            existing = db.execute("SELECT * FROM money_plans WHERE id=?", (identifier,)).fetchone()
            if existing is not None:
                if existing["kind"] == "reminder":
                    prior = Reminder.model_validate(self.open(existing))
                    if (
                        prior.model_dump(mode="json", include=set(ReminderDraft.model_fields))
                        == fields
                    ):
                        return prior
                raise DevelopmentError("This reminder ID already belongs to a different draft.")
            plan = Reminder(**value.model_dump(), dates=repeat_dates(value, now))
            sealed = self.vault.seal(
                plan.model_dump(mode="json"), self.context("reminder", identifier)
            )
            db.execute(
                "INSERT INTO money_plans VALUES (?,'reminder',1,?,?)",
                (identifier, now.timestamp(), sealed),
            )
            for when in plan.dates:
                row = db.execute(
                    "INSERT INTO alarms (due,title,kind) VALUES (?,'Money reminder','money_review') RETURNING id",
                    (when.timestamp(),),
                ).fetchone()
                db.execute("INSERT INTO money_alerts VALUES (?,?)", (identifier, row["id"]))
            recorded(db, owner, "money_reminder_scheduled", identifier)
            return plan

    def cancel(self, owner: str, identifier: UUID, now: datetime) -> None:
        key = str(identifier)
        with self.store.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute(
                "SELECT * FROM money_plans WHERE kind='reminder' AND id=?", (key,)
            ).fetchone()
            if row is None:
                raise DevelopmentError("This reminder was not found.")
            value = Reminder.model_validate(self.open(row))
            if value.cancelled:
                return
            value.cancelled = True
            sealed = self.vault.seal(value.model_dump(mode="json"), self.context("reminder", key))
            removed = db.execute(
                """
                DELETE FROM alarms WHERE due>? AND kind='money_review'
                AND id IN (SELECT alarm_id FROM money_alerts WHERE plan_id=?) RETURNING id
                """,
                (now.timestamp(), key),
            ).fetchall()
            db.executemany(
                "DELETE FROM money_alerts WHERE plan_id=? AND alarm_id=?",
                [(key, item["id"]) for item in removed],
            )
            db.execute(
                "UPDATE money_plans SET data=?,updated=?,revision=revision+1 WHERE id=?",
                (sealed, now.timestamp(), key),
            )
            recorded(db, owner, "money_reminder_cancelled", key)
