"""Local objectives, action ranking, reviews, and the decision journal."""

from datetime import date, datetime, timedelta
from sqlite3 import Connection, Row
from typing import Annotated, Literal, Self

from pydantic import Field, StrictBool, StringConstraints, model_validator

from . import audit
from .federation.broker import Database
from .federation.schemas import Contract, Label, Summary
from .federation.source import Source
from .permissions import Permission

Area = Literal["life", "career", "wealth"]
Horizon = Literal["year", "quarter", "week"]
Cadence = Literal["week", "month", "quarter"]
Status = Literal["open", "done", "cut"]
Metric = Annotated[float, Field(ge=-1e12, le=1e12)]
Key = Annotated[int, Field(strict=True, ge=1, le=2**63 - 1)]
ReviewText = Annotated[str, StringConstraints(strict=True, max_length=4000)]


class PlanningError(ValueError):
    """A user-facing planning validation error."""


def period(day: date, cadence: Horizon | Cadence) -> tuple[date, date]:
    if cadence == "week":
        start = day - timedelta(days=day.weekday())
        return start, start + timedelta(days=7)
    span = {"month": 1, "quarter": 3, "year": 12}[cadence]
    month = day.month - (day.month - 1) % span
    return date(day.year, month, 1), date(
        day.year + (month + span - 1) // 12, (month + span - 1) % 12 + 1, 1
    )


class Objective(Contract):
    title: Label
    area: Area
    horizon: Horizon
    period_start: date
    metric: Label
    baseline: Metric
    target: Metric
    parent_id: Key | None = None

    @model_validator(mode="after")
    def valid_target(self) -> Self:
        if self.baseline == self.target:
            raise ValueError("The target must differ from the baseline.")
        if not 1900 <= self.period_start.year <= 9998:
            raise ValueError("Choose a period from 1900 through 9998.")
        return self


class ProgressUpdate(Contract):
    current: Metric


class Goal(Objective):
    id: Key
    current: Metric
    updated: float

    @property
    def progress(self) -> float:
        return (self.current - self.baseline) / (self.target - self.baseline)

    def active(self, day: date) -> bool:
        start, end = period(self.period_start, self.horizon)
        return start <= day < end


class ActionDraft(Contract):
    title: Label
    details: Summary | None = None
    goal_id: Key | None = None
    due_on: date | None = None
    impact: Annotated[int, Field(strict=True, ge=1, le=5)] = 3
    minutes: Annotated[int, Field(strict=True, ge=5, le=480)] = 30
    learning: StrictBool = False


class ActionUpdate(Contract):
    status: Status


class ActionEdit(Contract):
    title: Label | None = None
    details: Summary | None = None
    due_on: date | None = None
    clear_due: StrictBool = False
    impact: Annotated[int, Field(strict=True, ge=1, le=5)] | None = None
    minutes: Annotated[int, Field(strict=True, ge=5, le=480)] | None = None

    @model_validator(mode="after")
    def has_change(self) -> Self:
        if self.clear_due and self.due_on is not None:
            raise ValueError("Choose a due date or clear it, not both.")
        if not self.clear_due and all(
            getattr(self, name) is None
            for name in ("title", "details", "due_on", "impact", "minutes")
        ):
            raise ValueError("Choose at least one action field to change.")
        return self


class Action(ActionDraft):
    id: Key
    status: Status
    created: float
    updated: float


class RankedAction(ActionDraft):
    id: Key | None = None
    source: Source
    goal_title: str | None = None
    reason: str = ""


def top_actions(
    actions: list[RankedAction], goals: dict[int, Goal], today: date, limit: int = 3
) -> list[RankedAction]:
    def priority(action: RankedAction) -> tuple[int, date, int, str]:
        goal = goals.get(action.goal_id) if action.goal_id is not None else None
        remaining = (action.due_on - today).days if action.due_on else None
        urgency = (
            12 if remaining is not None and remaining <= 0 else 6 if remaining in (1, 2) else 0
        )
        alignment = {"week": 8, "quarter": 6, "year": 4}[goal.horizon] if goal else 0
        score = 5 * action.impact + urgency + alignment + (2 if action.minutes <= 30 else 0)
        return -score, action.due_on or date.max, action.minutes, action.title.casefold()

    eligible = [
        action
        for action in actions
        if action.source.current and (action.goal_id is None or action.goal_id in goals)
    ]
    ordered: list[RankedAction] = []
    for action in sorted(eligible, key=priority)[:limit]:
        goal = goals.get(action.goal_id) if action.goal_id is not None else None
        context = f"Advances {goal.title}" if goal else "Independent action"
        if action.due_on is not None:
            days = (action.due_on - today).days
            if days < 0:
                context += " · Overdue"
            elif days <= 2:
                context += (" · Due today", " · Due tomorrow", " · Due in two days")[days]
        reason = f"{context} · impact {action.impact}/5 · {action.minutes} min"
        ordered.append(
            action.model_copy(update={"reason": reason, "goal_title": goal.title if goal else None})
        )
    return ordered


class ReviewPeriod(Contract):
    cadence: Cadence = "week"
    day: date | None = None

    @model_validator(mode="after")
    def valid_period(self) -> Self:
        if self.day and not 1900 <= self.day.year <= 9997:
            raise ValueError("Choose a review period from 1900 through 9997.")
        return self


class ReviewDraft(ReviewPeriod):
    moved: ReviewText = ""
    stalled: ReviewText = ""
    cut: ReviewText = ""
    plan: ReviewText = ""


class DecisionDraft(Contract):
    title: Label
    reasoning: Summary
    expected: Summary
    revisit_on: date


class DecisionUpdate(Contract):
    outcome: Summary
    lesson: Summary


class Decision(DecisionDraft):
    id: Key
    created: float
    reviewed: float | None = None
    outcome: str | None = None
    lesson: str | None = None


class GoalMovement(Contract):
    goal: Goal
    before: float
    after: float
    at: float


class Review(Contract):
    cadence: Cadence
    start: date
    end: date
    completed: list[Action]
    moved: list[GoalMovement]
    stalled: list[Action]
    cut: list[Action]
    next_actions: list[Action]
    notes: ReviewDraft | None


class Goals:
    def __init__(self, store: Database):
        self.store = store
        with store.connect() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS plan_goals (
                    id INTEGER PRIMARY KEY, title TEXT NOT NULL, area TEXT NOT NULL,
                    horizon TEXT NOT NULL, period_start TEXT NOT NULL, metric TEXT NOT NULL,
                    baseline REAL NOT NULL, target REAL NOT NULL, parent_id INTEGER,
                    current REAL NOT NULL, updated REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS plan_progress (
                    id INTEGER PRIMARY KEY, goal_id INTEGER NOT NULL, at REAL NOT NULL,
                    previous REAL NOT NULL, current REAL NOT NULL
                );
                CREATE INDEX IF NOT EXISTS plan_progress_time ON plan_progress(at);
                CREATE TABLE IF NOT EXISTS plan_actions (
                    id INTEGER PRIMARY KEY, title TEXT NOT NULL, details TEXT, goal_id INTEGER,
                    due_on TEXT, impact INTEGER NOT NULL, minutes INTEGER NOT NULL,
                    learning INTEGER NOT NULL, status TEXT NOT NULL,
                    created REAL NOT NULL, updated REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS plan_action_events (
                    id INTEGER PRIMARY KEY, action_id INTEGER NOT NULL, at REAL NOT NULL,
                    status TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS plan_action_history ON plan_action_events(action_id, at);
                CREATE TABLE IF NOT EXISTS plan_reviews (
                    cadence TEXT NOT NULL, start TEXT NOT NULL, notes TEXT NOT NULL,
                    PRIMARY KEY (cadence, start)
                );
                CREATE TABLE IF NOT EXISTS plan_decisions (
                    id INTEGER PRIMARY KEY, title TEXT NOT NULL, reasoning TEXT NOT NULL,
                    expected TEXT NOT NULL, revisit_on TEXT NOT NULL, created REAL NOT NULL,
                    reviewed REAL, outcome TEXT, lesson TEXT
                );
            """)

    @staticmethod
    def record(db: Connection, owner: str, name: str, identifier: int | str) -> None:
        audit.append(db, owner, name, "completed", str(identifier), Permission.DRAFT)

    @staticmethod
    def insert_goal(db: Connection, owner: str, value: Objective, now: datetime) -> int:
        start, _ = period(value.period_start, value.horizon)
        if value.parent_id is not None:
            row = db.execute("SELECT * FROM plan_goals WHERE id=?", (value.parent_id,)).fetchone()
            if row is None:
                raise PlanningError("The parent goal was not found.")
            parent = Goal.model_validate(dict(row))
            required = {"quarter": "year", "week": "quarter"}.get(value.horizon)
            if parent.horizon != required or parent.area != value.area or not parent.active(start):
                raise PlanningError("Select a parent in the same area and an enclosing period.")
        params = value.model_dump(mode="json")
        params.update(period_start=start.isoformat(), updated=now.timestamp())
        row = db.execute(
            """
            INSERT INTO plan_goals (title,area,horizon,period_start,metric,baseline,target,parent_id,current,updated)
            VALUES (:title,:area,:horizon,:period_start,:metric,:baseline,:target,:parent_id,:baseline,:updated)
            RETURNING id
            """,
            params,
        ).fetchone()
        identifier = int(row["id"])
        Goals.record(db, owner, "goal_created", identifier)
        return identifier

    def create_goal(self, owner: str, value: Objective, now: datetime) -> int:
        with self.store.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            return self.insert_goal(db, owner, value, now)

    def update_goal(
        self, owner: str, identifier: int, value: ProgressUpdate, now: datetime
    ) -> None:
        with self.store.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            old = db.execute("SELECT current FROM plan_goals WHERE id=?", (identifier,)).fetchone()
            if old is None:
                raise PlanningError("The goal was not found.")
            if old["current"] == value.current:
                return
            db.execute(
                "UPDATE plan_goals SET current=?,updated=? WHERE id=?",
                (value.current, now.timestamp(), identifier),
            )
            db.execute(
                "INSERT INTO plan_progress (goal_id,at,previous,current) VALUES (?,?,?,?)",
                (identifier, now.timestamp(), old["current"], value.current),
            )
            self.record(db, owner, "goal_progress", identifier)

    def objectives(self, *, active_on: date | None = None) -> list[Goal]:
        with self.store.connect() as db:
            rows = db.execute("SELECT * FROM plan_goals ORDER BY period_start DESC, id DESC")
            goals = [Goal.model_validate(dict(row)) for row in rows]
        return (
            goals[:150] if active_on is None else [goal for goal in goals if goal.active(active_on)]
        )

    @staticmethod
    def insert_action(db: Connection, owner: str, value: ActionDraft, now: datetime) -> int:
        if (
            value.goal_id is not None
            and not db.execute("SELECT 1 FROM plan_goals WHERE id=?", (value.goal_id,)).fetchone()
        ):
            raise PlanningError("The goal was not found.")
        params = value.model_dump(mode="json")
        params["at"] = now.timestamp()
        row = db.execute(
            """
            INSERT INTO plan_actions (title,details,goal_id,due_on,impact,minutes,learning,status,created,updated)
            VALUES (:title,:details,:goal_id,:due_on,:impact,:minutes,:learning,'open',:at,:at)
            RETURNING id
            """,
            params,
        ).fetchone()
        identifier = int(row["id"])
        Goals.record(db, owner, "action_created", identifier)
        return identifier

    def create_action(self, owner: str, value: ActionDraft, now: datetime) -> int:
        with self.store.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            return self.insert_action(db, owner, value, now)

    @staticmethod
    def action(row: Row) -> Action:
        return Action.model_validate({**dict(row), "learning": bool(row["learning"])})

    def actions(self, *, only_open: bool = False) -> list[Action]:
        with self.store.connect() as db:
            rows = db.execute(
                "SELECT * FROM plan_actions WHERE (?=0 OR status='open') ORDER BY updated DESC, id DESC",
                (only_open,),
            )
            return [self.action(row) for row in (rows if only_open else rows.fetchmany(150))]

    def update_action(
        self, owner: str, identifier: int, value: ActionUpdate, now: datetime
    ) -> None:
        with self.store.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT status FROM plan_actions WHERE id=?", (identifier,)).fetchone()
            if row is None:
                raise PlanningError("The action was not found.")
            if row["status"] == value.status:
                return
            db.execute(
                "UPDATE plan_actions SET status=?,updated=? WHERE id=?",
                (value.status, now.timestamp(), identifier),
            )
            db.execute(
                "INSERT INTO plan_action_events (action_id,at,status) VALUES (?,?,?)",
                (identifier, now.timestamp(), value.status),
            )
            self.record(db, owner, "action_status", identifier)

    def edit_action(self, owner: str, identifier: int, value: ActionEdit, now: datetime) -> None:
        with self.store.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            if not db.execute("SELECT 1 FROM plan_actions WHERE id=?", (identifier,)).fetchone():
                raise PlanningError("The action was not found.")
            changes = value.model_dump(exclude_none=True, exclude={"clear_due"}, mode="json")
            if value.clear_due:
                changes["due_on"] = None
            assignments = ",".join(f"{name}=?" for name in changes)
            db.execute(
                f"UPDATE plan_actions SET {assignments},updated=? WHERE id=?",
                (*changes.values(), now.timestamp(), identifier),
            )
            self.record(db, owner, "action_edited", identifier)

    def review(self, value: ReviewPeriod, now: datetime) -> Review:
        start, end = period(value.day or now.date(), value.cadence)
        _, next_end = period(end, value.cadence)
        since, until = [
            datetime.combine(day, datetime.min.time(), now.tzinfo).timestamp()
            for day in (start, end)
        ]
        through = min(until, now.timestamp() + 1e-6)
        with self.store.connect() as db:
            review = db.execute(
                "SELECT notes FROM plan_reviews WHERE cadence=? AND start=?",
                (value.cadence, start.isoformat()),
            ).fetchone()
            actions = db.execute(
                """
                SELECT plan_actions.*,
                    COALESCE((SELECT status FROM plan_action_events e WHERE e.action_id=plan_actions.id
                      AND e.at<? ORDER BY at DESC, id DESC LIMIT 1), 'open') AS then_status,
                    (SELECT at FROM plan_action_events e WHERE e.action_id=plan_actions.id
                      AND e.at<? ORDER BY at DESC, id DESC LIMIT 1) AS changed
                FROM plan_actions WHERE created<?
                """,
                (through, through, through),
            ).fetchall()
            changes = db.execute(
                "SELECT * FROM plan_progress WHERE at>=? AND at<? ORDER BY at, id",
                (since, through),
            )
            movement: dict[int, tuple[float, float, float]] = {}
            for row in changes:
                identifier = row["goal_id"]
                previous = movement[identifier][0] if identifier in movement else row["previous"]
                movement[identifier] = (previous, row["current"], row["at"])
            goal_rows = db.execute("SELECT * FROM plan_goals")
            moved = [
                GoalMovement(
                    goal=Goal.model_validate(dict(row)),
                    before=movement[row["id"]][0],
                    after=movement[row["id"]][1],
                    at=movement[row["id"]][2],
                )
                for row in goal_rows
                if row["id"] in movement
            ]

        completed, stalled, next_actions = [], [], []
        boundary = min(end, now.date() + timedelta(days=1))
        for row in actions:
            action = Action.model_validate(
                {
                    **{
                        key: row[key] for key in row.keys() if key not in ("then_status", "changed")
                    },
                    "learning": bool(row["learning"]),
                    "status": row["then_status"],
                    "updated": row["changed"] or row["created"],
                }
            )
            if action.status == "done" and action.updated >= since:
                completed.append(action)
            if action.status == "open" and action.due_on is not None and action.due_on < boundary:
                stalled.append(action)
            if (
                action.status == "open"
                and action.due_on is not None
                and end <= action.due_on < next_end
            ):
                next_actions.append(action)
        stalled.sort(key=lambda item: (item.due_on or date.max, -item.impact, item.id))
        next_actions.sort(key=lambda item: (-item.impact, item.due_on or date.max, item.id))
        return Review(
            cadence=value.cadence,
            start=start,
            end=end,
            completed=completed[:30],
            moved=moved[:30],
            stalled=stalled[:30],
            cut=[action for action in stalled if action.impact <= 2][:10],
            next_actions=next_actions[:15],
            notes=ReviewDraft.model_validate_json(review["notes"]) if review else None,
        )

    def save_review(self, owner: str, value: ReviewDraft, now: datetime) -> None:
        start, _ = period(value.day or now.date(), value.cadence)
        with self.store.connect() as db:
            db.execute(
                """
                INSERT INTO plan_reviews VALUES (?,?,?)
                ON CONFLICT(cadence, start) DO UPDATE SET notes=excluded.notes
                """,
                (value.cadence, start.isoformat(), value.model_dump_json()),
            )
            self.record(db, owner, "review_saved", f"{value.cadence} {start.isoformat()}")

    def decisions(self) -> list[Decision]:
        with self.store.connect() as db:
            rows = db.execute(
                "SELECT * FROM plan_decisions ORDER BY reviewed IS NOT NULL, revisit_on, id DESC LIMIT 100"
            )
            return [Decision.model_validate(dict(row)) for row in rows]

    def create_decision(self, owner: str, value: DecisionDraft, now: datetime) -> int:
        if value.revisit_on < now.date():
            raise PlanningError("Choose a revisit date no earlier than today.")
        with self.store.connect() as db:
            row = db.execute(
                """
                INSERT INTO plan_decisions (title,reasoning,expected,revisit_on,created)
                VALUES (?,?,?,?,?) RETURNING id
                """,
                (
                    value.title,
                    value.reasoning,
                    value.expected,
                    value.revisit_on.isoformat(),
                    now.timestamp(),
                ),
            ).fetchone()
            identifier = int(row["id"])
            self.record(db, owner, "decision_logged", identifier)
            return identifier

    def revisit(self, owner: str, identifier: int, value: DecisionUpdate, now: datetime) -> None:
        with self.store.connect() as db:
            result = db.execute(
                "UPDATE plan_decisions SET outcome=?,lesson=?,reviewed=? WHERE id=?",
                (value.outcome, value.lesson, now.timestamp(), identifier),
            )
            if result.rowcount == 0:
                raise PlanningError("The decision was not found.")
            self.record(db, owner, "decision_reviewed", identifier)
