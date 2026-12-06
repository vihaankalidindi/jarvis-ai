"""Compose a daily briefing from the local plan and broker snapshots."""

from datetime import date, datetime, timedelta
from typing import Any

from pydantic import AwareDatetime

from .config import BriefingSettings
from .federation.broker import DataBroker
from .federation.schemas import Contract, RecordFilter
from .federation.source import Source
from .goals import Decision, Goals, RankedAction, top_actions
from .intelligence import News, digest, distinct_news


class CalendarLine(Contract):
    title: str
    start: AwareDatetime
    end: AwareDatetime
    location: str | None = None
    source: Source


class Deadline(Contract):
    title: str
    due_on: date
    at: AwareDatetime | None = None
    source: Source


class Briefing(Contract):
    day: date
    timezone: str
    generated_at: AwareDatetime
    daily_time: str | None
    weekly_time: str | None
    top: list[RankedAction]
    calendar: list[CalendarLine]
    deadlines: list[Deadline]
    learning: RankedAction | None
    news: list[News]
    health: str
    decisions_due: list[Decision]


def health_line(groups: dict[str, list[dict[str, Any]]]) -> str:
    missing = [label for label, records in groups.items() if not records]
    stale = [
        label
        for label, records in groups.items()
        if any(record["freshness"] == "stale" or record["conflict"] for record in records)
    ]
    parts = []
    if missing:
        parts.append("awaiting snapshots for " + ", ".join(missing))
    if stale:
        parts.append("stale or conflicting snapshots for " + ", ".join(stale))
    if not parts:
        return "Calendar, deadline and news snapshots are current."
    return ". ".join(part.capitalize() for part in parts) + "."


def build_briefing(
    goals: Goals,
    broker: DataBroker | None,
    settings: BriefingSettings,
    now: datetime,
    *,
    filed: set[str] | None = None,
    remember: bool = False,
    watched: tuple[str, ...] = (),
) -> Briefing:
    zone = settings.zone_info
    now = now.astimezone(zone)
    today = now.date()
    start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    end = start + timedelta(days=1)
    due_before = today + timedelta(days=7)
    goals_today = {goal.id: goal for goal in goals.objectives(active_on=today) if goal.progress < 1}
    local = goals.actions(only_open=True)
    actions = [
        RankedAction(
            **task.model_dump(exclude={"status", "created", "updated"}),
            source=Source.local(task.updated, now),
        )
        for task in local
    ]
    deadlines = [
        Deadline(title=task.title, due_on=task.due_on, source=Source.local(task.updated, now))
        for task in local
        if task.due_on is not None and task.due_on < due_before
    ]
    calendar: list[CalendarLine] = []
    news: list[News] = []
    health = "Muse is off. This briefing uses your local plan."
    if broker is not None:
        snapshots = {
            kind: broker.read(kind, RecordFilter(), limit=600, remember=remember)
            for kind in (
                "calendar_event",
                "task",
                "assignment",
                "job_posting",
                "career_deadline",
                "news_item",
            )
        }
        completed = filed or set()
        for record in snapshots["calendar_event"]:
            event = CalendarLine(source=Source.imported(record), **record["payload"])
            if event.start < end and event.end > start:
                calendar.append(event)
        local_keys = {(action.title.casefold(), action.due_on) for action in actions}
        for kind in ("task", "assignment", "job_posting", "career_deadline"):
            for record in snapshots[kind]:
                payload = record["payload"]
                if (
                    payload.get("status") == "done"
                    or payload.get("completed")
                    or f"{kind}:{record['id']}" in completed
                ):
                    continue
                source = Source.imported(record)
                at = datetime.fromisoformat(payload["due_at"]) if payload.get("due_at") else None
                due_on = at.astimezone(zone).date() if at else None
                title = payload["title"]
                if kind == "task" and (title.casefold(), due_on) in local_keys:
                    continue
                if kind == "task":
                    actions.append(
                        RankedAction(
                            title=title,
                            details=payload.get("details"),
                            due_on=due_on,
                            source=source,
                        )
                    )
                if due_on is not None and due_on < due_before:
                    deadlines.append(Deadline(title=title, due_on=due_on, at=at, source=source))
        news = digest(distinct_news(snapshots["news_item"], now), now, settings.topics, watched)
        health = health_line(
            {
                "calendar": snapshots["calendar_event"],
                "deadlines": [
                    *snapshots["assignment"],
                    *snapshots["task"],
                    *snapshots["job_posting"],
                    *snapshots["career_deadline"],
                ],
                "news": snapshots["news_item"],
            }
        )
    calendar.sort(key=lambda event: (event.start, event.title))
    deadlines.sort(key=lambda item: (not item.source.current, item.due_on, item.title.casefold()))

    learning = top_actions(
        [action for action in actions if action.learning], goals_today, today, limit=1
    )
    return Briefing(
        day=today,
        timezone=settings.timezone,
        generated_at=now,
        daily_time=settings.daily_time,
        weekly_time=settings.weekly_time,
        top=top_actions(actions, goals_today, today),
        calendar=calendar[:30],
        deadlines=deadlines[:20],
        learning=learning[0] if learning else None,
        news=news,
        health=health,
        decisions_due=[
            item for item in goals.decisions() if item.reviewed is None and item.revisit_on <= today
        ][:10],
    )
