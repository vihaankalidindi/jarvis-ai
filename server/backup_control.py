"""GUI controls for the installed app's encrypted, owner-scheduled backups."""

import asyncio
import json
import os
import plistlib
import sqlite3
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from zipfile import BadZipFile

from fastapi import FastAPI, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, StrictBool

from core.permissions import Permission
from scripts.backup import create, restore
from scripts.scheduled_backup import active_data

from .control import PREFIX, local_package
from .tools import Toolbox


class BackupPlan(BaseModel):
    model_config = ConfigDict(extra="forbid")
    destinations: list[str] = Field(min_length=1, max_length=3)
    scheduled: StrictBool = False
    hour: int = Field(default=2, ge=0, le=23)
    approved: StrictBool


class Approved(BaseModel):
    model_config = ConfigDict(extra="forbid")
    approved: StrictBool


class RestoreRequest(Approved):
    archive: str


class ActivateRequest(Approved):
    data_dir: str


def support_dir() -> Path:
    return Path(os.environ["JARVIS_SUPPORT_DIR"]).resolve()


def read_plan(support: Path) -> dict:
    path = support / "backup" / "settings.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}


def write_private(path: Path, value: str) -> None:
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    draft = path.with_suffix(path.suffix + ".tmp")
    with os.fdopen(os.open(draft, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as file:
        file.write(value)
    draft.replace(path)


def recipient(support: Path) -> str:
    private = support / "backup" / "identity.txt"
    keygen = os.environ["JARVIS_AGE_KEYGEN_BIN"]
    if not private.is_file():
        private.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        subprocess.run([keygen, "-o", str(private)], check=True, capture_output=True, timeout=30)
        private.chmod(0o600)
    result = subprocess.run(
        [keygen, "-y", str(private)], check=True, capture_output=True, text=True, timeout=30
    )
    value = result.stdout.strip()
    if not value.startswith("age1"):
        raise ValueError("Could not read the local backup recipient.")
    return value


def destinations(support: Path, names: list[str]) -> list[Path]:
    selected = []
    data = active_data(support).resolve()
    for value in names:
        folder = Path(value).expanduser().resolve()
        if (
            not folder.is_dir()
            or folder.is_relative_to(data)
            or folder.is_relative_to(support / "backup")
        ):
            raise ValueError("Choose existing backup folders outside Jarvis data and keys.")
        if folder not in selected:
            selected.append(folder)
    if not selected:
        raise ValueError("Choose at least one backup folder.")
    return selected


def schedule(support: Path, source: Path, python: Path, enabled: bool, hour: int) -> None:
    plist = Path.home() / "Library/LaunchAgents/local.jarvis.backup.plist"
    label = f"gui/{os.getuid()}"
    if plist.exists():
        subprocess.run(
            ["/bin/launchctl", "bootout", label, str(plist)],
            check=False,
            capture_output=True,
            timeout=15,
        )
    if not enabled:
        plist.unlink(missing_ok=True)
        return
    plist.parent.mkdir(parents=True, exist_ok=True)
    value = {
        "Label": "local.jarvis.backup",
        "ProgramArguments": [str(python), "-m", "scripts.scheduled_backup", str(support)],
        "WorkingDirectory": str(source),
        "StartCalendarInterval": {"Hour": hour, "Minute": 0},
        "StandardOutPath": str(support / "backup" / "backup.log"),
        "StandardErrorPath": str(support / "backup" / "backup-error.log"),
    }
    write_private(plist, plistlib.dumps(value).decode("utf-8"))
    subprocess.run(
        ["/bin/launchctl", "bootstrap", label, str(plist)],
        check=True,
        capture_output=True,
        timeout=15,
    )


def backup_status(support: Path) -> dict:
    plan = read_plan(support)
    restores = support / "restores"
    return {
        "destinations": plan.get("destinations", []),
        "scheduled": plan.get("scheduled", False),
        "hour": plan.get("hour", 2),
        "recipient": plan.get("recipient", ""),
        "active_data": str(active_data(support)),
        "restores": [
            str(path)
            for path in sorted(restores.iterdir())
            if path.is_dir() and (path / "jarvis.sqlite3").is_file()
        ]
        if restores.is_dir()
        else [],
        "ready": Path(os.environ.get("JARVIS_AGE_BIN", "")).is_file(),
    }


def install_backup_control(app: FastAPI, toolbox: Toolbox) -> None:
    lock = asyncio.Lock()

    @app.get(f"{PREFIX}/backup")
    def status(request: Request) -> dict:
        local_package(request)
        return backup_status(support_dir())

    @app.post(f"{PREFIX}/backup/configure")
    def configure(value: BackupPlan, request: Request) -> dict:
        local_package(request, value.approved)
        support = support_dir()
        try:
            folders = destinations(support, value.destinations)
            public = recipient(support)
            plan = {
                "destinations": [str(path) for path in folders],
                "scheduled": value.scheduled,
                "hour": value.hour,
                "recipient": public,
            }
            write_private(support / "backup" / "settings.json", json.dumps(plan) + "\n")
            source = Path(__file__).resolve().parent.parent
            schedule(support, source, Path(os.sys.executable), value.scheduled, value.hour)
        except (OSError, ValueError, subprocess.SubprocessError) as exc:
            raise HTTPException(422, f"Could not configure encrypted backup: {exc}") from exc
        toolbox.store.record(
            request.state.owner,
            "backup",
            "configured",
            "Encrypted backup destinations and schedule",
            Permission.ACT,
        )
        return backup_status(support)

    @app.post(f"{PREFIX}/backup/run")
    async def run_now(value: Approved, request: Request) -> dict:
        local_package(request, value.approved)
        if lock.locked():
            raise HTTPException(409, "A backup is already running.")
        async with lock:
            support = support_dir()
            plan = read_plan(support)
            if not plan.get("recipient"):
                raise HTTPException(422, "Choose encrypted backup folders first.")
            try:
                copies = await asyncio.to_thread(
                    create,
                    os.environ["JARVIS_AGE_BIN"],
                    active_data(support),
                    plan["recipient"],
                    destinations(support, plan["destinations"]),
                )
            except (OSError, ValueError, sqlite3.Error, subprocess.SubprocessError) as exc:
                raise HTTPException(503, f"Encrypted backup failed: {exc}") from exc
            toolbox.store.record(
                request.state.owner,
                "backup",
                "completed",
                "Encrypted backup created",
                Permission.ACT,
            )
            return {"copies": [str(path) for path in copies]}

    @app.post(f"{PREFIX}/backup/restore")
    async def restore_copy(value: RestoreRequest, request: Request) -> dict:
        local_package(request, value.approved)
        support = support_dir()
        archive = Path(value.archive).expanduser().resolve()
        if not archive.is_file() or not archive.name.endswith(".zip.age"):
            raise HTTPException(422, "Choose an encrypted Jarvis backup file.")
        folder = support / "restores" / datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        try:
            folder.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            await asyncio.to_thread(
                restore,
                os.environ["JARVIS_AGE_BIN"],
                archive,
                support / "backup" / "identity.txt",
                folder,
            )
        except (OSError, ValueError, BadZipFile, sqlite3.Error, subprocess.SubprocessError) as exc:
            raise HTTPException(422, f"Could not restore this encrypted backup: {exc}") from exc
        toolbox.store.record(
            request.state.owner,
            "backup",
            "restored",
            "Restored to a new data folder",
            Permission.ACT,
        )
        return {"data_dir": str(folder)}

    @app.post(f"{PREFIX}/backup/activate")
    def activate(value: ActivateRequest, request: Request) -> dict:
        local_package(request, value.approved)
        support = support_dir()
        chosen = Path(value.data_dir).resolve()
        if (
            chosen != (support / "data").resolve()
            and chosen.parent != (support / "restores").resolve()
        ):
            raise HTTPException(422, "Choose the original data or a restored copy inside Jarvis.")
        if not (chosen / "jarvis.sqlite3").is_file():
            raise HTTPException(422, "This data folder is unavailable.")
        write_private(support / "active-data", str(chosen) + "\n")
        toolbox.store.record(
            request.state.owner,
            "backup",
            "activated",
            "Selected restored data for next launch",
            Permission.ACT,
        )
        return {"status": "saved", "restart_required": True}
