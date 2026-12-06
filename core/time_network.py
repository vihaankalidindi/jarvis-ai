"""Brokered agenda and local relationship records for the owner's private workspace."""

from datetime import date, datetime, time, timedelta
from typing import Any, Literal
from uuid import UUID

from pydantic import AwareDatetime

from .config import BriefingSettings
from .federation.broker import DataBroker
from .federation.schemas import (
    Assignment,
    CalendarEvent,
    ContactInteraction,
    Contract,
    Grade,
    Label,
    RecordFilter,
    Summary,
)
from .federation.source import Source
from .goals import Goals
from .lab_store import LabRecord, LabStore


class AgendaEvent(CalendarEvent):
    source: Source


class Coursework(Contract):
    course: str
    title: str
    due_at: AwareDatetime | None
    completed: bool
    source: Source


class Mark(Contract):
    course: str
    title: str
    score: str
    maximum: str
    source: Source


class FocusBlock(Contract):
    title: Label
    start: AwareDatetime
    end: AwareDatetime
    reason: str


class Contact(Contract):
    name: Label
    organization: Label | None = None
    met_at: Label | None = None
    cares_about: Summary | None = None
    can_help_me: Summary | None = None
    can_help_them: Summary | None = None
    event_notes: Summary | None = None
    next_contact_on: date | None = None


class Followup(Contract):
    contact_id: UUID
    kind: Literal["follow_up", "thank_you", "reconnect", "event_prep"]
    due_on: date
    context: Summary | None = None
    done: bool = False


class MessageDraft(Contract):
    contact_id: UUID
    kind: Literal["linkedin", "thank_you", "informational_interview"]
    subject: Label
    body: Summary


class NetworkContact(LabRecord[Contact]):
    last_contact: datetime | None
    last_source: Source | None


class TimeView(Contract):
    timezone: str
    generated_at: AwareDatetime
    events: list[AgendaEvent]
    assignments: list[Coursework]
    grades: list[Mark]
    focus: list[FocusBlock]


class NetworkView(Contract):
    contacts: list[NetworkContact]
    followups: list[LabRecord[Followup]]
    drafts: list[LabRecord[MessageDraft]]


def imported(broker: DataBroker, kind: str) -> list[dict[str, Any]]:
    return broker.read(kind, RecordFilter(), limit=600, remember=True)


def agenda(broker: DataBroker, goals: Goals, settings: BriefingSettings, now: datetime) -> TimeView:
    now = now.astimezone(settings.zone_info)
    end = now + timedelta(days=14)
    events = [
        AgendaEvent(source=Source.imported(row), **row["payload"])
        for row in imported(broker, "calendar_event")
    ]
    events = sorted(
        (event for event in events if event.end > now and event.start < end),
        key=lambda event: event.start,
    )
    assignments = [
        Coursework(
            source=Source.imported(row), **Assignment.model_validate(row["payload"]).model_dump()
        )
        for row in imported(broker, "assignment")
    ]
    assignments.sort(key=lambda item: (item.completed, item.due_at or end, item.title))
    grades = [
        Mark(
            course=grade.course,
            title=grade.title,
            score=str(grade.score),
            maximum=str(grade.maximum),
            source=Source.imported(row),
        )
        for row in imported(broker, "grade")
        for grade in [Grade.model_validate(row["payload"])]
    ]
    busy = [
        (event.start.astimezone(settings.zone_info), event.end.astimezone(settings.zone_info))
        for event in events
    ]
    focus: list[FocusBlock] = []
    pending = goals.actions(only_open=True)
    for day_index in range(7):
        day = now.date() + timedelta(days=day_index)
        for hour in (9, 11, 14, 16):
            start = datetime.combine(day, time(hour), settings.zone_info)
            stop = start + timedelta(minutes=75)
            if start <= now or any(
                start < other_end and stop > other_start for other_start, other_end in busy
            ):
                continue
            if any(start < block.end and stop > block.start for block in focus):
                continue
            due = next(
                (
                    item
                    for item in assignments
                    if not item.completed
                    and item.due_at
                    and item.due_at.astimezone(settings.zone_info).date() >= day
                ),
                None,
            )
            task = next(
                (item for item in pending if item.due_on is None or item.due_on >= day), None
            )
            if due and due.due_at:
                title = f"Study · {due.course}"
                reason = f"{due.title} is due {due.due_at.astimezone(settings.zone_info).date()}."
            elif task:
                title = task.title
                reason = "Protected time for an open action."
            else:
                continue
            focus.append(FocusBlock(title=title, start=start, end=stop, reason=reason))
            if len(focus) == 5:
                return TimeView(
                    timezone=settings.timezone,
                    generated_at=now,
                    events=events[:100],
                    assignments=assignments[:100],
                    grades=grades[:100],
                    focus=focus,
                )
    return TimeView(
        timezone=settings.timezone,
        generated_at=now,
        events=events[:100],
        assignments=assignments[:100],
        grades=grades[:100],
        focus=focus,
    )


def network(rows: LabStore, broker: DataBroker, now: datetime) -> NetworkView:
    contacts = rows.records("contact", Contact, now)
    interactions = [
        (ContactInteraction.model_validate(row["payload"]), Source.imported(row))
        for row in imported(broker, "contact_interaction")
    ]
    enriched = []
    for contact in contacts:
        matches = [
            (item.occurred_at, source)
            for item, source in interactions
            if item.contact_label.casefold() == contact.value.name.casefold()
        ]
        last = max(matches, key=lambda match: match[0]) if matches else None
        enriched.append(
            NetworkContact(
                **contact.model_dump(),
                last_contact=last[0] if last else None,
                last_source=last[1] if last else None,
            )
        )
    return NetworkView(
        contacts=enriched,
        followups=rows.records("followup", Followup, now),
        drafts=rows.records("event_prep", MessageDraft, now),
    )
