"""Private Money reports and reviewed ingestion for the signed-in owner."""

import base64
import binascii
from collections import Counter
from datetime import datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, FastAPI, HTTPException, Query, Request
from pydantic import AwareDatetime, ValidationError

from core.config import BriefingSettings
from core.federation.broker import DataBroker, hash_key
from core.federation.privacy import SensitiveData, canonical
from core.federation.schemas import Contract, Label
from core.money import Money, MoneyQuery, MoneyReport, Projection, ProjectionInput, project
from core.money_plans import (
    CancelReminder,
    MoneyPlans,
    Reminder,
    ReminderDraft,
    SavingsGoal,
    SavingsSave,
)
from core.permissions import Permission
from core.statements import StatementCommit, StatementError, StatementUpload, statement_records

from .dashboard import PREFIX
from .muse_store import BridgeStore
from .tools import Toolbox

APPROVAL_SECONDS = 900
APPROVAL_CONTEXT = "money-statement-preview"


class PreviewProof(Contract):
    owner: Label
    at: AwareDatetime
    fingerprint: str


class ImportPreview(Contract):
    approval: str
    counts: dict[str, int]
    samples: list[dict[str, object]]


class MoneyWorkspace(Contract):
    report: MoneyReport
    goals: list[SavingsGoal]
    reminders: list[Reminder]


def reviewed_input(upload: StatementUpload, now: datetime) -> list[dict[str, object]]:
    try:
        return statement_records(upload, now)
    except StatementError as exc:
        raise HTTPException(422, str(exc)) from None


def install_money(
    app: FastAPI,
    toolbox: Toolbox,
    bridge: BridgeStore,
    broker: DataBroker,
    settings: BriefingSettings,
) -> None:
    router = APIRouter(prefix=f"{PREFIX}/money")
    money = Money(broker)
    plans = MoneyPlans(toolbox.store, bridge.vault)

    def now() -> datetime:
        return datetime.fromtimestamp(bridge.clock(), settings.zone_info)

    def audit(
        request: Request, action: str, detail: str, permission: Permission = Permission.READ
    ) -> None:
        toolbox.store.record(request.state.owner, action, "completed", detail, permission)

    @router.get("")
    def read(query: Annotated[MoneyQuery, Query()], request: Request) -> MoneyWorkspace:
        stamp = now()
        report = money.report(query, stamp, settings.timezone)
        audit(request, "money_report", "Opened private report")
        return MoneyWorkspace(
            report=report,
            goals=plans.goals(report.balances.accounts, report.currency, stamp),
            reminders=plans.reminders(),
        )

    @router.post("/import/preview")
    def preview(upload: StatementUpload, request: Request) -> ImportPreview:
        stamp = now()
        rows = reviewed_input(upload, stamp)
        proof = PreviewProof(
            owner=request.state.owner, at=stamp, fingerprint=hash_key(canonical(rows).decode())
        )
        sealed = bridge.vault.seal(proof.model_dump(mode="json"), APPROVAL_CONTEXT)
        approval = base64.urlsafe_b64encode(sealed).decode("ascii").rstrip("=")
        counts = Counter(str(row["type"]) for row in rows)
        audit(request, "money_import_preview", f"{len(rows)} records", Permission.DRAFT)
        return ImportPreview(
            approval=approval,
            counts=counts,
            samples=[
                {"type": row["type"], "observed_at": row["observed_at"], "payload": row["payload"]}
                for row in rows[:6]
            ],
        )

    @router.post("/import/save", status_code=201)
    def ingest(value: StatementCommit, request: Request) -> dict[str, int]:
        try:
            encoded = value.approval
            raw = base64.b64decode(
                encoded + "=" * (-len(encoded) % 4), altchars=b"-_", validate=True
            )
            proof = PreviewProof.model_validate(bridge.vault.open(raw, APPROVAL_CONTEXT))
        except (ValueError, ValidationError, binascii.Error):
            raise HTTPException(409, "Refresh the statement preview before saving.") from None
        age = now().timestamp() - proof.at.timestamp()
        if proof.owner != request.state.owner or not 0 <= age < APPROVAL_SECONDS:
            raise HTTPException(409, "Refresh the statement preview before saving.")
        upload = StatementUpload.model_validate(value.model_dump(exclude={"approval"}))
        rows = reviewed_input(upload, proof.at.astimezone(settings.zone_info))
        if proof.fingerprint != hash_key(canonical(rows).decode()):
            raise HTTPException(
                409, "The statement changed. Review the current file before saving."
            )
        return bridge.ingest_statement(request.state.owner, rows)

    @router.post("/projection")
    def projection(value: ProjectionInput, request: Request) -> Projection:
        result = project(value, now())
        audit(request, "money_projection", "Calculated illustrative scenarios")
        return result

    @router.post("/goals")
    def save_goal(value: SavingsSave, request: Request) -> dict[str, bool]:
        try:
            plans.save(request.state.owner, value, now())
        except SensitiveData as exc:
            raise HTTPException(
                422, "Use a goal name and account nickname without restricted identifiers."
            ) from exc
        return {"saved": True}

    @router.post("/reminders", status_code=201)
    def schedule(value: ReminderDraft, request: Request) -> Reminder:
        try:
            return plans.schedule(request.state.owner, value, now())
        except SensitiveData as exc:
            raise HTTPException(
                422, "Remove credentials or account identifiers from the reminder."
            ) from exc

    @router.post("/reminders/{identifier}/cancel")
    def cancel(identifier: UUID, value: CancelReminder, request: Request) -> dict[str, bool]:
        plans.cancel(request.state.owner, identifier, now())
        return {"cancelled": value.confirmed}

    app.include_router(router)
