"""Schedule private briefing and review alerts through the existing reminder queue."""

from datetime import datetime, timezone

from core import audit
from core.briefing import build_briefing
from core.capture import CaptureInbox
from core.config import BriefingSettings
from core.goals import Goals, ReviewPeriod, period
from core.intelligence import watch_terms
from core.lab_store import LabStore
from core.permissions import Permission


class PlanningSchedule:
    def __init__(
        self,
        goals: Goals,
        capture: CaptureInbox,
        settings: BriefingSettings,
        lab: LabStore | None = None,
    ):
        self.goals = goals
        self.capture = capture
        self.settings = settings
        self.zone = settings.zone_info
        self.lab = lab
        with goals.store.connect() as db:
            db.execute("""
                CREATE TABLE IF NOT EXISTS planning_runs (
                    kind TEXT NOT NULL, day TEXT NOT NULL, prepared REAL NOT NULL,
                    PRIMARY KEY (kind, day)
                )
            """)

    def pending(self, kind: str, day: str) -> bool:
        with self.goals.store.connect() as db:
            return (
                db.execute(
                    "SELECT 1 FROM planning_runs WHERE kind=? AND day=?", (kind, day)
                ).fetchone()
                is None
            )

    def ready(self, kind: str, day: str, title: str, now: datetime) -> None:
        with self.goals.store.connect() as db:
            added = db.execute(
                "INSERT OR IGNORE INTO planning_runs VALUES (?,?,?)", (kind, day, now.timestamp())
            )
            if added.rowcount:
                db.execute(
                    "INSERT INTO alarms (due,title,kind) VALUES (?,?,?)",
                    (now.timestamp(), title, kind),
                )
                audit.append(db, "scheduler", kind, "completed", day, Permission.READ)

    def tick(self, instant: datetime | None = None) -> None:
        now = (instant or datetime.now(timezone.utc)).astimezone(self.zone)
        day = now.date().isoformat()
        if self.settings.due(self.settings.daily_time, now.time()) and self.pending(
            "briefing", day
        ):
            build_briefing(
                self.goals,
                self.capture.broker,
                self.settings,
                now,
                filed=self.capture.filed(),
                remember=True,
                watched=watch_terms(self.lab, now),
            )
            self.ready("briefing", day, "Daily briefing is ready", now)
        start, _ = period(now.date(), "week")
        week = start.isoformat()
        if (
            now.weekday() == 6
            and self.settings.due(self.settings.weekly_time, now.time())
            and self.pending("weekly_review", week)
        ):
            self.goals.review(ReviewPeriod(), now)
            self.ready("weekly_review", week, "Weekly review is ready", now)

    def start(self):
        from apscheduler.schedulers.asyncio import AsyncIOScheduler

        scheduler = AsyncIOScheduler(timezone=self.zone)
        scheduler.add_job(
            self.tick,
            "interval",
            seconds=60,
            coalesce=True,
            max_instances=1,
            next_run_time=datetime.now(timezone.utc),
        )
        scheduler.start()
        return scheduler
