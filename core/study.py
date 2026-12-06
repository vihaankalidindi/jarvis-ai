"""Certification plans, note-derived cards, quizzes, and review dates."""

import re
from datetime import date, datetime, timedelta
from typing import Annotated, Literal
from uuid import UUID

from pydantic import Field, StringConstraints, model_validator

from .development import Body, DevelopmentError, Key, Revision, recorded
from .federation.broker import Database, hash_key
from .federation.schemas import Contract, Label, Summary
from .skills import LearningSource, NoteKind

Rating = Literal["again", "hard", "good", "easy"]


class PlanDraft(Contract):
    title: Label
    target_on: date | None = None
    notes: Summary | None = None


class Certification(PlanDraft):
    id: Key
    total: int
    due: int


class CardDraft(Contract):
    prompt: Label
    answer: Annotated[
        str, StringConstraints(strict=True, strip_whitespace=True, min_length=1, max_length=1400)
    ]


class NoteRef(Contract):
    kind: NoteKind
    id: UUID


class CardPreview(Contract):
    text: Body | None = None
    source: NoteRef | None = None

    @model_validator(mode="after")
    def choose_one(self) -> "CardPreview":
        if (self.text is None) == (self.source is None):
            raise ValueError("Paste notes or choose one imported record.")
        return self


class CardBatch(Contract):
    cards: Annotated[list[CardDraft], Field(min_length=1, max_length=20)]
    source: NoteRef | None = None


class Card(CardDraft):
    id: Key
    revision: Revision
    interval_days: int
    due_on: date
    source_name: str | None
    source_at: float | None


class GradeCard(Contract):
    rating: Rating
    revision: Revision


class Quiz(Contract):
    card_id: Key
    prompt: Label
    choices: list[str]


class QuizAnswer(Contract):
    card_id: Key
    choice: Annotated[
        str, StringConstraints(strict=True, strip_whitespace=True, min_length=1, max_length=1400)
    ]


class QuizFeedback(Contract):
    correct: bool
    answer: str


PAIR = re.compile(
    r"^\s*(?:[-*]\s+|\d+\.\s+)?(.{2,120}?)(?::\s+|\s+[—–]\s+|\s+means\s+|\s+is\s+)(.+?)\s*$", re.I
)


def from_notes(text: str) -> list[CardDraft]:
    result: list[CardDraft] = []
    seen: set[str] = set()
    code = False
    for line in text.splitlines():
        if line.strip().startswith("```"):
            code = not code
            continue
        if code or line.strip().startswith(("#", ">")):
            continue
        match = PAIR.match(line)
        if match:
            concept = match[1].replace("**", "").strip()
            answer = match[2].strip("* ")
            if not concept or not answer or concept.casefold() in seen:
                continue
            question = concept if concept.endswith("?") else f"What is {concept}?"
            result.append(CardDraft(prompt=question, answer=answer[:1400]))
            seen.add(concept.casefold())
        if len(result) == 20:
            break
    return result


def interval(previous: int, rating: Rating) -> int:
    days = {
        "again": 1,
        "hard": max(2, round(previous * 1.2)),
        "good": max(3, 2 * previous),
        "easy": max(5, 3 * previous),
    }[rating]
    return min(days, 180)


class Study:
    def __init__(self, store: Database):
        self.store = store
        with store.connect() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS study_plans (
                    id INTEGER PRIMARY KEY, folded TEXT NOT NULL UNIQUE, data TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS study_cards (
                    id INTEGER PRIMARY KEY, plan_id INTEGER NOT NULL, folded TEXT NOT NULL,
                    prompt TEXT NOT NULL, answer TEXT NOT NULL, revision INTEGER NOT NULL DEFAULT 0,
                    interval_days INTEGER NOT NULL DEFAULT 0, due_on TEXT NOT NULL,
                    source_name TEXT, source_at REAL, source_ref TEXT,
                    UNIQUE(plan_id, folded)
                );
                CREATE INDEX IF NOT EXISTS study_due ON study_cards(plan_id, due_on);
            """)

    def save_plan(self, owner: str, value: PlanDraft) -> int:
        with self.store.connect() as db:
            row = db.execute(
                """
                INSERT INTO study_plans (folded,data) VALUES (?,?)
                ON CONFLICT(folded) DO UPDATE SET data=excluded.data RETURNING id
                """,
                (value.title.casefold(), value.model_dump_json()),
            ).fetchone()
            identifier = int(row["id"])
            recorded(db, owner, "study_plan_saved", identifier)
            return identifier

    def plans(self, today: date) -> list[Certification]:
        with self.store.connect() as db:
            return [
                Certification(
                    **PlanDraft.model_validate_json(row["data"]).model_dump(),
                    id=row["id"],
                    total=row["total"],
                    due=row["due"],
                )
                for row in db.execute(
                    """
                    SELECT p.*, COUNT(c.id) AS total, COUNT(CASE WHEN c.due_on<=? THEN 1 END) AS due
                    FROM study_plans p LEFT JOIN study_cards c ON p.id=c.plan_id
                    GROUP BY p.id ORDER BY p.id DESC LIMIT 100
                    """,
                    (today.isoformat(),),
                )
            ]

    def add_cards(
        self,
        owner: str,
        plan_id: int,
        drafts: list[CardDraft],
        today: date,
        source: LearningSource | None = None,
    ) -> int:
        with self.store.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            if not db.execute("SELECT 1 FROM study_plans WHERE id=?", (plan_id,)).fetchone():
                raise DevelopmentError("The certification plan was not found.")
            result = db.executemany(
                """
                INSERT OR IGNORE INTO study_cards
                    (plan_id,folded,prompt,answer,due_on,source_name,source_at,source_ref)
                    VALUES (?,?,?,?,?,?,?,?)
                """,
                [
                    (
                        plan_id,
                        " ".join(item.prompt.casefold().split()),
                        item.prompt,
                        item.answer,
                        today.isoformat(),
                        source.source.name if source else None,
                        source.source.fetched_at.timestamp() if source else None,
                        f"{source.kind}:{source.id}" if source else None,
                    )
                    for item in drafts
                ],
            )
            count = result.rowcount
            recorded(db, owner, "study_cards_saved", f"{plan_id} ({count})")
            return count

    def cards(self, plan_id: int, *, due_by: date | None = None, limit: int = 180) -> list[Card]:
        when = due_by.isoformat() if due_by else None
        with self.store.connect() as db:
            return [
                Card.model_validate(dict(row))
                for row in db.execute(
                    """
                    SELECT id,prompt,answer,revision,interval_days,due_on,source_name,source_at
                    FROM study_cards WHERE plan_id=? AND (? IS NULL OR due_on<=?)
                    ORDER BY due_on,id LIMIT ?
                    """,
                    (plan_id, when, when, limit),
                )
            ]

    def grade(
        self, owner: str, plan_id: int, card_id: int, value: GradeCard, now: datetime
    ) -> date:
        with self.store.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            card = db.execute(
                "SELECT interval_days,revision FROM study_cards WHERE id=? AND plan_id=?",
                (card_id, plan_id),
            ).fetchone()
            if card is None:
                raise DevelopmentError("The study card was not found.")
            if card["revision"] != value.revision:
                raise DevelopmentError("This card was already reviewed. Refresh your study queue.")
            days = interval(card["interval_days"], value.rating)
            due = now.date() + timedelta(days=days)
            db.execute(
                "UPDATE study_cards SET interval_days=?,due_on=?,revision=revision+1 WHERE id=?",
                (days, due.isoformat(), card_id),
            )
            recorded(db, owner, "study_card_reviewed", f"{card_id} {value.rating}")
            return due

    @staticmethod
    def options(card: Card, cards: list[Card]) -> list[str]:
        distinct = {
            item.answer for item in cards if item.answer.casefold() != card.answer.casefold()
        }
        ordered = sorted(distinct, key=lambda answer: hash_key(f"{card.id}:{answer}"))
        return sorted(
            [card.answer, *ordered[:3]], key=lambda answer: hash_key(f"{answer}:{card.id}")
        )

    def quiz(self, plan_id: int) -> list[Quiz]:
        cards = self.cards(plan_id)
        return [
            Quiz(card_id=card.id, prompt=card.prompt, choices=choices)
            for card in cards[:8]
            if len(choices := self.options(card, cards)) >= 2
        ]

    def grade_quiz(self, plan_id: int, value: QuizAnswer) -> QuizFeedback:
        pool = self.cards(plan_id)
        card = next((item for item in pool[:8] if item.id == value.card_id), None)
        if card is None or value.choice not in self.options(card, pool):
            raise DevelopmentError("Refresh the practice quiz and choose one of its answers.")
        return QuizFeedback(correct=card.answer == value.choice, answer=card.answer)
