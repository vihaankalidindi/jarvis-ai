"""Signed-in time and relationship workspace with exact action approvals."""

from datetime import datetime, time, timedelta
from uuid import UUID

from fastapi import APIRouter, FastAPI, HTTPException, Request

from core.config import BriefingSettings
from core.development import DevelopmentError
from core.federation.broker import DataBroker
from core.goals import Goals
from core.lab_store import LabDraft, LabStore
from core.permissions import Permission, ToolResult
from core.time_network import (
    Contact,
    Followup,
    FocusBlock,
    MessageDraft,
    NetworkView,
    TimeView,
    agenda,
    network,
)

from .dashboard import PREFIX
from .tools import Toolbox


def install_time_network(
    app: FastAPI,
    toolbox: Toolbox,
    rows: LabStore,
    broker: DataBroker,
    goals: Goals,
    settings: BriefingSettings,
) -> None:
    router = APIRouter(prefix=f"{PREFIX}/organize")

    def now() -> datetime:
        return datetime.now(settings.zone_info)

    def audit(request: Request, name: str) -> None:
        toolbox.store.record(
            request.state.owner, name, "completed", "Opened private workspace", Permission.READ
        )

    @router.get("/time")
    def time_view(request: Request) -> TimeView:
        result = agenda(broker, goals, settings, now())
        audit(request, "time_read")
        return result

    @router.post("/time/propose")
    def propose_event(value: FocusBlock, request: Request) -> ToolResult:
        stamp = now()
        if value.start <= stamp or value.end <= value.start:
            raise HTTPException(422, "Choose a future block with an end after its start.")
        return toolbox.invoke(
            request.state.owner,
            "calendar_create",
            {
                "title": value.title,
                "start": value.start.isoformat(),
                "end": value.end.isoformat(),
            },
        )

    @router.get("/time/direct")
    def direct_calendar(request: Request) -> ToolResult:
        start = now()
        return toolbox.invoke(
            request.state.owner,
            "calendar_list",
            {
                "start": start.isoformat(),
                "end": (start + timedelta(days=7)).isoformat(),
            },
        )

    @router.get("/network")
    def network_view(request: Request) -> NetworkView:
        result = network(rows, broker, now())
        audit(request, "network_read")
        return result

    @router.post("/network/contacts")
    def contact(value: LabDraft[Contact], request: Request) -> dict[str, int]:
        revision = rows.save(request.state.owner, "contact", value, now())
        return {"revision": revision}

    @router.post("/network/followups")
    def followup(value: LabDraft[Followup], request: Request) -> dict[str, int]:
        known = {item.id for item in rows.records("contact", Contact, now())}
        if value.value.contact_id not in known:
            raise DevelopmentError("Choose a saved contact.")
        return {"revision": rows.save(request.state.owner, "followup", value, now())}

    @router.post("/network/drafts")
    def message(value: LabDraft[MessageDraft], request: Request) -> dict[str, int]:
        known = {item.id for item in rows.records("contact", Contact, now())}
        if value.value.contact_id not in known:
            raise DevelopmentError("Choose a saved contact.")
        return {"revision": rows.save(request.state.owner, "event_prep", value, now())}

    @router.post("/network/followups/{identifier}/remind")
    def remind(identifier: UUID, request: Request) -> ToolResult:
        followups = rows.records("followup", Followup, now())
        followup = next((item for item in followups if item.id == identifier), None)
        if followup is None or followup.value.done:
            raise HTTPException(404, "This follow-up is unavailable.")
        contact = next(
            (
                candidate
                for candidate in rows.records("contact", Contact, now())
                if candidate.id == followup.value.contact_id
            ),
            None,
        )
        if contact is None:
            raise HTTPException(409, "The contact is unavailable.")
        due = datetime.combine(followup.value.due_on, time(9), settings.zone_info)
        if due <= now():
            raise HTTPException(422, "Choose a future follow-up date.")
        return toolbox.invoke(
            request.state.owner,
            "reminder_create",
            {
                "title": f"{followup.value.kind.replace('_', ' ').title()} · {contact.value.name}",
                "due": due.isoformat(),
            },
        )

    app.include_router(router)
