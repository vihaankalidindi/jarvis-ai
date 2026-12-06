import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Annotated

from pydantic import StringConstraints

from core.permissions import Permission

from .tools import Args, Label, Tool, ToolError, Toolbox

MESSAGE_SCRIPT = Path(__file__).resolve().parent.parent / "clients/macos/SendMessage.applescript"
ADDRESS = re.compile(r"(?:\+[1-9][0-9]{6,14}|[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,})")
BUNDLE = re.compile(r"[A-Za-z0-9]+(?:[.\-][A-Za-z0-9]+)+")


class Message(Args):
    recipient: Label
    body: Annotated[str, StringConstraints(min_length=1, max_length=4000)]


class NamedAction(Args):
    name: Label


def run_mac(command: list[str], failure: str) -> None:
    try:
        result = subprocess.run(command, capture_output=True, timeout=45, check=False)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ToolError(failure) from exc
    if result.returncode:
        raise ToolError(failure)


def setting(name: str) -> tuple[str, ...]:
    if name not in os.environ:
        return ()
    values = json.loads(os.environ[name])
    if not isinstance(values, list) or any(
        not isinstance(value, str) or not value.strip() or len(value) > 200 or "\0" in value for value in values
    ):
        raise ValueError(f"{name} must be a JSON array of names.")
    return tuple(dict.fromkeys(values))


class MacActions:
    def __init__(self, *, messages: bool, apps: tuple[str, ...], shortcuts: tuple[str, ...], home: tuple[str, ...]):
        if any(not BUNDLE.fullmatch(bundle) for bundle in apps):
            raise ValueError("Use macOS bundle identifiers for JARVIS_MAC_APPS.")
        self.messages = messages
        self.apps = frozenset(apps)
        self.shortcuts = frozenset(shortcuts)
        self.home = frozenset(home)

    @classmethod
    def configure(cls, toolbox: Toolbox) -> None:
        if sys.platform == "darwin":
            cls(
                messages=os.environ.get("JARVIS_MESSAGES") == "1",
                apps=setting("JARVIS_MAC_APPS"), shortcuts=setting("JARVIS_SHORTCUTS"),
                home=setting("JARVIS_HOME_SHORTCUTS"),
            ).install(toolbox)

    def install(self, toolbox: Toolbox) -> None:
        if self.messages:
            toolbox.tools["message_send"] = Tool(
                "Propose sending an iMessage from the Mac. Ask for a full phone number or email if missing.",
                Message, self.message, Permission.ACT, self.message_preview,
            )
        if self.apps:
            toolbox.tools["app_open"] = Tool(
                f"Propose opening an approved Mac app by bundle ID. Available: {', '.join(sorted(self.apps))}.",
                NamedAction, self.app, Permission.ACT, lambda args: self.preview(args.name, self.apps, "Open app"),
            )
        if self.shortcuts:
            toolbox.tools["shortcut_run"] = Tool(
                f"Propose running an approved Mac Shortcut. Available: {', '.join(sorted(self.shortcuts))}.",
                NamedAction, self.shortcut, Permission.ACT,
                lambda args: self.preview(args.name, self.shortcuts, "Run Shortcut"),
            )
        if self.home:
            toolbox.tools["home_control"] = Tool(
                f"Propose a HomeKit action using a Mac Shortcut. Available: {', '.join(sorted(self.home))}.",
                NamedAction, self.home_control, Permission.ACT,
                lambda args: self.preview(args.name, self.home, "Run HomeKit Shortcut"),
            )

    @staticmethod
    def preview(name: str, allowed: frozenset[str], action: str) -> str:
        if name not in allowed:
            raise ToolError("Choose an item configured by the server owner.")
        return f"{action} {name!r} on the Mac"

    @staticmethod
    def message_preview(args: Message) -> str:
        if not ADDRESS.fullmatch(args.recipient) or not args.body.strip() or "\0" in args.body:
            raise ToolError("Provide the exact message and an international phone number or email address.")
        return f"Send an iMessage to {args.recipient}\n{args.body}"

    def message(self, args: Message) -> str:
        self.message_preview(args)
        run_mac(["/usr/bin/osascript", str(MESSAGE_SCRIPT), args.recipient, args.body],
                "Messages could not confirm that it sent the message. Check the Mac app and Automation permission.")
        return f"Messages accepted the message to {args.recipient}."

    def app(self, args: NamedAction) -> str:
        self.preview(args.name, self.apps, "Open app")
        run_mac(["/usr/bin/open", "-b", args.name], "The Mac could not open the app.")
        return f"Opened {args.name}."

    def _shortcut(self, name: str, allowed: frozenset[str], action: str) -> str:
        self.preview(name, allowed, action)
        run_mac(["/usr/bin/shortcuts", "run", "--", name], "The Mac Shortcut did not complete.")
        return f"Completed the Shortcut {name!r}."

    def shortcut(self, args: NamedAction) -> str:
        return self._shortcut(args.name, self.shortcuts, "Run Shortcut")

    def home_control(self, args: NamedAction) -> str:
        return self._shortcut(args.name, self.home, "Run HomeKit Shortcut")
