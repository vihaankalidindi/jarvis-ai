"""Career references and original defensive interview practice questions."""

import re
from dataclasses import dataclass
from datetime import date
from typing import Literal

from .development import Body, DevelopmentError
from .federation.schemas import Contract

Category = Literal["behavioral", "technical"]


class Reference(Contract):
    title: str
    url: str
    checked_on: date = date(2026, 12, 6)


NICE = Reference(title="NIST NICE Framework", url="https://www.nist.gov/nice/framework")
SECURITY_PLUS = Reference(
    title="CompTIA Security+ exam objectives",
    url=(
        "https://assets.ctfassets.net/82ripq7fjls2/6TYWUym0Nudqa8nGEnegjG/"
        "efe4d00ab0b7980a594b83edf67db802/CompTIA_Security__SY0-801_Exam_Objectives__2.0_.pdf"
    ),
)
CISSP = Reference(
    title="ISC2 CISSP experience requirements",
    url="https://www.isc2.org/Certifications/CISSP/CISSP-Experience-Requirements",
)
CISM = Reference(
    title="ISACA CISM certification requirements",
    url="https://www.isaca.org/credentialing/cism/get-cism-certified",
)


class RoadmapStep(Contract):
    stage: str
    roles: str
    direction: str
    evidence: str
    sources: list[Reference]


ROADMAP = (
    RoadmapStep(
        stage="First year",
        roles="Student IT support, campus technical clubs",
        direction="Learn operating systems, networking, identity basics, and how to explain a risk.",
        evidence="Write a short access review or backup recovery walkthrough using sample records.",
        sources=[NICE],
    ),
    RoadmapStep(
        stage="Internship preparation",
        roles="Security operations, audit, risk, or IT internships",
        direction="Practice log triage, asset inventory, and basic control testing. Compare your study plan with Security+ objectives.",
        evidence="Build two documented defensive projects and prepare one interview example from each.",
        sources=[NICE, SECURITY_PLUS],
    ),
    RoadmapStep(
        stage="Early career",
        roles="Security analyst, risk analyst, security engineer",
        direction="Own a recurring control, investigation process, or risk assessment and measure how it improves.",
        evidence="Keep examples of measurable results and track experience across the CISSP domains as it accumulates.",
        sources=[NICE, CISSP],
    ),
    RoadmapStep(
        stage="Technical lead or manager",
        roles="Senior analyst, security architect, security manager",
        direction="Run cross-team incident exercises, translate risk into priorities, and mentor a teammate.",
        evidence="Document program outcomes and check eligibility for CISSP or CISM when your experience aligns.",
        sources=[NICE, CISSP, CISM],
    ),
    RoadmapStep(
        stage="Executive responsibility",
        roles="Security director, head of security, CISO",
        direction="Own security strategy, governance, investment decisions, and executive reporting.",
        evidence="Show how a program reduced business risk and how you communicated remaining choices.",
        sources=[NICE, CISM],
    ),
)


class Question(Contract):
    id: str
    category: Category
    prompt: str


@dataclass(frozen=True)
class Criterion:
    label: str
    signals: tuple[str, ...]


@dataclass(frozen=True)
class Exercise:
    question: Question
    criteria: tuple[Criterion, ...]


BANK = (
    Exercise(
        Question(
            id="mistake",
            category="behavioral",
            prompt="Tell me about a project mistake and what you changed after it.",
        ),
        (
            Criterion(
                "Describe the situation and your responsibility",
                ("project", "responsible", "assigned"),
            ),
            Criterion(
                "Explain your own action",
                ("i changed", "i tested", "i documented", "i fixed", "i asked"),
            ),
            Criterion(
                "Describe the result or what you learned",
                ("result", "learned", "improved", "reduced"),
            ),
        ),
    ),
    Exercise(
        Question(
            id="priorities",
            category="behavioral",
            prompt="How did you handle two competing deadlines?",
        ),
        (
            Criterion(
                "Explain your prioritization criteria",
                ("impact", "urgent", "dependencies", "priority"),
            ),
            Criterion(
                "Describe the tradeoff or conversation",
                ("communicated", "discussed", "told", "tradeoff"),
            ),
            Criterion(
                "Share what changed after your decision", ("result", "met", "finished", "learned")
            ),
        ),
    ),
    Exercise(
        Question(
            id="risk-brief",
            category="behavioral",
            prompt="Describe how you explained a technical risk to someone outside your team.",
        ),
        (
            Criterion(
                "Identify the audience and their decision",
                ("audience", "manager", "decision", "stakeholder"),
            ),
            Criterion(
                "Connect the risk to a business impact", ("impact", "cost", "downtime", "customer")
            ),
            Criterion(
                "Explain the next step you recommended",
                ("recommended", "next step", "mitigate", "option"),
            ),
        ),
    ),
    Exercise(
        Question(
            id="feedback",
            category="behavioral",
            prompt="Tell me about feedback that changed how you worked.",
        ),
        (
            Criterion("Name the feedback you received", ("feedback", "suggested", "told me")),
            Criterion("Explain the change you made", ("changed", "practiced", "asked", "reworked")),
            Criterion(
                "Ground the outcome in an example", ("result", "measured", "improved", "learned")
            ),
        ),
    ),
    Exercise(
        Question(
            id="access-review",
            category="technical",
            prompt="How would you review access to a shared system for least privilege?",
        ),
        (
            Criterion(
                "Start from an inventory of current access",
                ("inventory", "permissions", "roles", "access list"),
            ),
            Criterion(
                "Compare access to documented job needs",
                ("role", "business need", "access policy", "least privilege"),
            ),
            Criterion(
                "Record exceptions and arrange approval",
                ("approval", "exceptions", "document", "audit"),
            ),
        ),
    ),
    Exercise(
        Question(
            id="log-triage",
            category="technical",
            prompt="Several unusual login alerts appear at once. How would you triage them?",
        ),
        (
            Criterion("Check scope and log context", ("scope", "logs", "timestamp", "baseline")),
            Criterion(
                "Preserve evidence and validate the alerts",
                ("evidence", "corroborate", "verify", "validate"),
            ),
            Criterion(
                "Escalate or contain according to the runbook",
                ("runbook", "escalate", "contain", "incident lead"),
            ),
        ),
    ),
    Exercise(
        Question(
            id="risk-register",
            category="technical",
            prompt="How would you rank two risks for a team with one week to reduce exposure?",
        ),
        (
            Criterion(
                "Compare the likelihood of each risk", ("likelihood", "probability", "frequency")
            ),
            Criterion(
                "Assess consequences and existing controls",
                ("impact", "severity", "controls", "consequence"),
            ),
            Criterion(
                "Name the owner and the review plan", ("owner", "monitor", "review", "deadline")
            ),
        ),
    ),
    Exercise(
        Question(
            id="recovery",
            category="technical",
            prompt="How would you show that your team can recover from local data loss?",
        ),
        (
            Criterion(
                "Define recovery requirements", ("rpo", "rto", "recovery point", "recovery time")
            ),
            Criterion("Test restoring a known backup", ("restore", "recovery test", "test backup")),
            Criterion(
                "Verify recovered data and record the results",
                ("verify", "integrity", "document", "record"),
            ),
        ),
    ),
)


class Answer(Contract):
    question_id: str
    text: Body


class Feedback(Contract):
    question: Question
    covered: list[str]
    improve: list[str]


def assess(value: Answer) -> Feedback:
    item = next((exercise for exercise in BANK if exercise.question.id == value.question_id), None)
    if item is None:
        raise DevelopmentError("Choose a question from the interview bank.")
    covered: list[str] = []
    improve: list[str] = []
    for criterion in item.criteria:
        mentioned = any(
            re.search(rf"\b{re.escape(signal)}\b", value.text, re.I) for signal in criterion.signals
        )
        (covered if mentioned else improve).append(criterion.label)
    return Feedback(question=item.question, covered=covered, improve=improve)
