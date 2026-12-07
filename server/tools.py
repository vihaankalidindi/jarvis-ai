import ipaddress
import json
import os
import sqlite3
import subprocess
from collections.abc import Callable
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from time import time
from typing import Annotated
from urllib.parse import urlsplit

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, StringConstraints, ValidationError

from core.permissions import Permission, ToolResult

from .storage import Store

Label = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]


class ToolError(RuntimeError):
    pass


class Args(BaseModel):
    model_config = ConfigDict(extra="forbid")


class CalendarRange(Args):
    start: AwareDatetime
    end: AwareDatetime


class CalendarEvent(CalendarRange):
    title: Label


class CalendarChange(CalendarEvent):
    event_id: Label


class Reminder(Args):
    title: Label
    due: AwareDatetime


class Timer(Args):
    title: Label = "Timer"
    seconds: int = Field(strict=True, ge=1, le=7 * 86400)


class Note(Args):
    title: Label
    body: Annotated[str, StringConstraints(min_length=1, max_length=16_000)]


class FilePath(Args):
    root: int = Field(default=0, strict=True, ge=0)
    path: Annotated[str, StringConstraints(min_length=1, max_length=512)] = "."


@dataclass(frozen=True)
class Tool:
    description: str
    args: type[Args]
    run: Callable[[Args], str]
    permission: Permission
    confirm: Callable[[Args], str] | None = None
    visible: bool = True

    def __post_init__(self) -> None:
        if (self.permission == Permission.ACT) != (self.confirm is not None):
            raise ValueError("ACT tools require a confirmation preview. Other tools run directly.")


def apple_call(program: Path, operation: str, args: dict) -> str:
    try:
        completed = subprocess.run(
            [str(program), operation], input=json.dumps(args), capture_output=True,
            text=True, encoding="utf-8", timeout=45, check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ToolError("The Mac integration could not be reached.") from exc
    if completed.returncode:
        raise ToolError(completed.stderr.strip()[:500] or "The Mac integration rejected the action.")
    return completed.stdout.strip()


class Toolbox:
    def __init__(
        self, store: Store, *, roots: tuple[Path, ...] = (),
        apple: Path | None = None, caldav_url: str | None = None,
        disabled: frozenset[str] = frozenset(),
    ):
        self.store = store
        self.roots = tuple(root.resolve() for root in roots)
        self.apple = apple
        self.caldav_url = caldav_url
        self.disabled = disabled
        self.tools = {
            "calendar_list": Tool(
                "Read calendar events in the requested time range.", CalendarRange, self.calendar_list,
                Permission.READ,
            ),
            "calendar_create": Tool(
                "Propose a new calendar event.", CalendarEvent, self.calendar_create, Permission.ACT,
                lambda a: f"Add {a.title!r} to your calendar from {a.start.isoformat()} to {a.end.isoformat()}",
            ),
            "reminder_create": Tool(
                "Propose a reminder at an exact time.", Reminder, self.reminder, Permission.ACT,
                lambda a: f"Create reminder {a.title!r} for {a.due.isoformat()}",
            ),
            "timer_start": Tool(
                "Propose a local timer for a number of seconds.", Timer, self.timer, Permission.ACT,
                lambda a: f"Start {a.title!r} for {a.seconds} seconds",
            ),
            "notes_create": Tool(
                "Save a requested draft or note in the local notes database.", Note, self.note,
                Permission.DRAFT,
            ),
            "notes_list": Tool("Read the most recent local notes.", Args, self.notes, Permission.READ),
        }
        if apple is not None:
            self.tools["calendar_update"] = Tool(
                "Propose changing an existing calendar event using its identifier.", CalendarChange,
                self.calendar_update, Permission.ACT,
                lambda a: f"Change calendar event {a.event_id!r} to {a.title!r}, {a.start.isoformat()} to {a.end.isoformat()}",
            )
        if self.roots:
            self.tools.update({
                "files_list": Tool(
                    "List a directory in an approved root. Root numbers start at zero.", FilePath,
                    self.file_list, Permission.READ,
                ),
                "file_read": Tool(
                    "Read a UTF-8 file from an approved root.", FilePath, self.file_read, Permission.READ,
                ),
            })

    @classmethod
    def configured(cls) -> "Toolbox":
        state = Path(os.environ.get("JARVIS_DATA_DIR", "data")).expanduser()
        roots = tuple(Path(value).expanduser() for value in os.environ.get("JARVIS_FILE_ROOTS", "").split(os.pathsep) if value)
        apple = os.environ.get("JARVIS_APPLE_BRIDGE")
        try:
            disabled = json.loads(os.environ.get("JARVIS_DISABLED_TOOLS", "[]"))
        except ValueError:
            raise ValueError("Choose valid tool permissions in Jarvis settings.") from None
        if not isinstance(disabled, list) or any(not isinstance(name, str) for name in disabled):
            raise ValueError("Choose valid tool permissions in Jarvis settings.")
        return cls(Store(state / "jarvis.sqlite3"), roots=roots,
                   apple=Path(apple).expanduser().resolve() if apple else None,
                   caldav_url=os.environ.get("JARVIS_CALDAV_URL"), disabled=frozenset(disabled))

    def definitions(self) -> list[dict]:
        return [{"type": "function", "function": {
            "name": name, "description": f"{tool.permission}: {tool.description}",
            "parameters": tool.args.model_json_schema(),
        }} for name, tool in self.tools.items() if tool.visible and name not in self.disabled]

    def invoke(
        self, owner: str, name: str, arguments: dict, *, seen_writes: set[str] | None = None,
    ) -> ToolResult:
        tool = self.tools.get(name)
        if tool is None or not tool.visible or name in self.disabled:
            self.store.record(owner, "unknown", "rejected", "Unavailable tool requested")
            return {"text": "That tool is unavailable."}
        try:
            args = tool.args.model_validate(arguments)
            payload = args.model_dump(mode="json")
            if seen_writes is not None and tool.permission != Permission.READ:
                signature = json.dumps([name, payload], sort_keys=True)
                if signature in seen_writes:
                    self.store.record(owner, name, "rejected", "Duplicate request", tool.permission)
                    return {"text": "This request was already handled in this turn."}
                seen_writes.add(signature)
            if tool.permission == Permission.ACT:
                if tool.confirm is None:
                    raise ToolError("This action has no confirmation preview.")
                summary = tool.confirm(args)
                approval = self.store.propose(owner, name, payload, summary)
                return {"id": approval, "summary": summary}
            self.store.record(owner, name, "started", "Accepted tool request", tool.permission)
            result = tool.run(args)
        except ValidationError:
            self.store.record(owner, name, "rejected", "Invalid arguments", tool.permission)
            return {"text": "I need more specific information to use that tool."}
        except ToolError as exc:
            self.store.record(owner, name, "failed", "Tool reported a failure", tool.permission)
            return {"text": f"The tool failed. {exc}"}
        except (OSError, ValueError, sqlite3.Error):
            self.store.record(owner, name, "failed", "Tool could not finish", tool.permission)
            return {"text": "The tool could not finish. Check the server setup."}
        self.store.record(owner, name, "completed", "Returned a result", tool.permission)
        return {"text": result}

    def decide(self, owner: str, approval: str, approved: bool) -> str:
        claim = self.store.claim(approval, owner, approved)
        if claim is None:
            raise ToolError("This approval is expired, already used, or belongs to another device.")
        name = claim["tool"]
        if not approved:
            self.store.finish(approval, owner, name, "denied", "Declined by owner", answer="Action declined.")
            return "Action declined."
        tool = self.tools.get(name)
        try:
            if tool is None or tool.permission != Permission.ACT or name in self.disabled:
                raise ToolError("The approved tool is no longer configured.")
            result = tool.run(tool.args.model_validate_json(claim["args"]))
        except ToolError as exc:
            self.store.finish(approval, owner, name, "failed", "Approved action reported a failure")
            raise ToolError(f"The approved action failed. {exc}") from exc
        except (ValidationError, OSError, ValueError, sqlite3.Error) as exc:
            self.store.finish(approval, owner, name, "failed", "Approved action could not finish")
            raise ToolError("The approved action could not finish. Check the server setup.") from exc
        self.store.finish(approval, owner, name, "completed", "Approved action returned a result", answer=result)
        return result

    def _calendar(self, args: CalendarRange) -> None:
        if not 0 < (args.end - args.start).total_seconds() <= 31 * 86400:
            raise ToolError("Use a calendar range of up to 31 days, with the end after the start.")

    @contextmanager
    def _caldav(self):
        try:
            from caldav import DAVClient
            from caldav.lib.error import DAVError
        except ImportError as exc:
            raise ToolError("Install the optional CalDAV dependency first.") from exc

        url = urlsplit(self.caldav_url or "")
        host = url.hostname or ""
        try:
            address = ipaddress.ip_address(host)
            private = address.is_private or address in ipaddress.ip_network("100.64.0.0/10")
        except ValueError:
            private = host == "localhost" or host.endswith(".ts.net")
        if not private or url.scheme not in ("http", "https") or url.username is not None:
            raise ToolError("Set a private CalDAV address and keep credentials in the server environment.")
        client = DAVClient(
            url=self.caldav_url, username=os.environ.get("JARVIS_CALDAV_USER"),
            password=os.environ.get("JARVIS_CALDAV_PASSWORD"), timeout=12, enable_rfc6764=False,
            require_tls=url.scheme == "https",
        )
        client.session.trust_env = False
        request = client.session.request

        def private_request(method, address, **options):
            target = urlsplit(str(address))
            if (target.scheme, target.hostname, target.port) != (url.scheme, url.hostname, url.port):
                raise ToolError("The CalDAV server returned an address outside its configured origin.")
            options["allow_redirects"] = False
            return request(method, address, **options)

        client.session.request = private_request
        try:
            with client:
                yield client
        except (DAVError, OSError, ValueError) as exc:
            raise ToolError("Could not use the private CalDAV server. Check the address and credentials.") from exc

    def calendar_list(self, args: CalendarRange) -> str:
        self._calendar(args)
        if self.apple is not None:
            return apple_call(self.apple, "calendar-list", args.model_dump(mode="json"))
        if not self.caldav_url:
            raise ToolError("Configure EventKit on the Mac or a private CalDAV server.")
        with self._caldav() as client:
            items = [f"{item.icalendar_component.decoded('DTSTART')} — {item.icalendar_component.get('SUMMARY', 'Event')}"
                     for calendar in client.principal().calendars()
                     for item in calendar.search(start=args.start, end=args.end, event=True, expand=True)]
        return "\n".join(sorted(items)[:50]) or "Your calendar is clear in that range."

    def calendar_create(self, args: CalendarEvent) -> str:
        self._calendar(args)
        if self.apple is not None:
            return apple_call(self.apple, "calendar-create", args.model_dump(mode="json"))
        if not self.caldav_url:
            raise ToolError("Configure EventKit on the Mac or a private CalDAV server.")
        with self._caldav() as client:
            calendars = client.principal().calendars()
            if len(calendars) != 1:
                raise ToolError("Configure a CalDAV account with one target calendar for event creation.")
            calendars[0].save_event(dtstart=args.start, dtend=args.end, summary=args.title)
        return f"Added {args.title} to your calendar."

    def calendar_update(self, args: CalendarChange) -> str:
        self._calendar(args)
        return apple_call(self.apple, "calendar-update", args.model_dump(mode="json"))

    def reminder(self, args: Reminder) -> str:
        if args.due.timestamp() <= time():
            raise ToolError("Pick a reminder time in the future.")
        result = apple_call(self.apple, "reminder-create", args.model_dump(mode="json")) if self.apple else ""
        with self.store.connect() as db:
            db.execute("INSERT INTO alarms (due,title,kind) VALUES (?,?,?)",
                       (args.due.timestamp(), args.title, "reminder"))
        return result or f"Reminder set for {args.due.isoformat()}."

    def timer(self, args: Timer) -> str:
        with self.store.connect() as db:
            db.execute("INSERT INTO alarms (due,title,kind) VALUES (?,?,?)", (time() + args.seconds, args.title, "timer"))
        return f"Started {args.title} for {args.seconds} seconds."

    def note(self, args: Note) -> str:
        with self.store.connect() as db:
            db.execute("INSERT INTO notes (at,title,body) VALUES (?,?,?)", (time(), args.title, args.body))
        return f"Saved the note {args.title!r}."

    def notes(self, _: Args) -> str:
        with self.store.connect() as db:
            rows = db.execute("SELECT title, body FROM notes ORDER BY id DESC LIMIT 15").fetchall()
        return "\n".join(f"{row['title']}: {row['body'][:1000]}" for row in rows) or "There are no notes yet."

    def _path(self, args: FilePath) -> Path:
        relative = Path(args.path)
        if args.root >= len(self.roots) or relative.anchor or ".." in relative.parts:
            raise ToolError("Stay inside an approved file root.")
        root = self.roots[args.root]
        target = (root / relative).resolve(strict=True)
        if not target.is_relative_to(root):
            raise ToolError("Stay inside an approved file root.")
        return target

    def file_list(self, args: FilePath) -> str:
        folder = self._path(args)
        return "\n".join(sorted(path.name for path in folder.iterdir())[:200]) or "This folder is empty."

    def file_read(self, args: FilePath) -> str:
        target = self._path(args)
        if not target.is_file():
            raise ToolError("Choose a regular text file.")
        with target.open("rb") as file:
            content = file.read(48_001)
        if len(content) > 48_000 or b"\x00" in content:
            raise ToolError("Choose a UTF-8 text file smaller than 48 KB.")
        return content.decode("utf-8")
