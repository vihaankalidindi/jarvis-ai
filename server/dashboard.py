"""Tailscale dashboard, browser sessions, and local notifications."""

import asyncio
import ipaddress
import os
from collections import defaultdict, deque
from collections.abc import AsyncGenerator, Callable
from contextlib import aclosing
from dataclasses import dataclass
from pathlib import Path
from time import monotonic, time
from typing import Annotated, TypeVar
from urllib.parse import urlsplit
from uuid import UUID, uuid4

import httpx
from fastapi import FastAPI, HTTPException, Request, Response, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, StringConstraints, ValidationError
from starlette.requests import HTTPConnection

from .access import TAILNET_IPV4, TAILNET_IPV6
from .dashboard_auth import matching_step, read_secret
from .dashboard_store import SESSION_SECONDS, CaptureConflict, DashboardStore

COOKIE = "jarvis_session"
PREFIX = "/v1/dashboard"
CAPTURE = f"{PREFIX}/capture"
LOGIN = f"{PREFIX}/login"


def local_ntfy_url(value: str) -> str:
    try:
        url = urlsplit(value)
        host = url.hostname or ""
        port = url.port
        address = ipaddress.ip_address(host) if host != "localhost" else None
    except ValueError as exc:
        raise ValueError("Use a loopback or numeric Tailscale URL for ntfy.") from exc
    private = (
        address is None or address.is_loopback or address in TAILNET_IPV4 or address in TAILNET_IPV6
    )
    if (
        not private
        or url.scheme not in ("http", "https")
        or url.username is not None
        or not url.path.strip("/")
        or url.query
        or url.fragment
        or port == 0
        or any(character.isspace() for character in value)
    ):
        raise ValueError("Use a loopback or numeric Tailscale URL with a private ntfy topic.")
    return value


@dataclass(frozen=True)
class DashboardSettings:
    assets: Path
    secret: bytes
    ntfy_url: str | None = None

    @classmethod
    def configured(cls, data_dir: Path, *, tailnet_enabled: bool) -> "DashboardSettings | None":
        if os.environ.get("JARVIS_DASHBOARD") != "1":
            return None
        if tailnet_enabled and os.environ.get("JARVIS_DASHBOARD_DEV") == "1":
            raise ValueError("Dashboard development credentials require a loopback-only server.")
        directory = Path(__file__).resolve().parent.parent / "web" / "dist"
        assets = Path(os.environ.get("JARVIS_WEB_DIST", str(directory))).expanduser().resolve()
        if not all(
            (assets / name).is_file() for name in ("index.html", "manifest.webmanifest", "sw.js")
        ) or not all((assets / name).is_dir() for name in ("assets", "icons")):
            raise ValueError("Build the dashboard with npm ci and npm run build in web/.")
        secret = read_secret(data_dir)
        if secret is None:
            raise ValueError(
                "Enroll an authenticator with python -m server.dashboard_setup enroll."
            )
        ntfy = os.environ.get("JARVIS_NTFY_URL")
        return cls(assets=assets, secret=secret, ntfy_url=local_ntfy_url(ntfy) if ntfy else None)


class DashboardAccess:
    def __init__(self, app, *, database: DashboardStore):
        self.app = app
        self.database = database

    async def __call__(self, scope, receive, send):
        if scope["type"] not in ("http", "websocket"):
            await self.app(scope, receive, send)
            return
        path = scope["path"]
        state = scope["state"]
        dashboard = path.startswith(PREFIX + "/")
        remote_api = state["owner"] != "local" and path.startswith("/v1/")
        if dashboard or remote_api:
            request = HTTPConnection(scope)
            bearer = path == CAPTURE and request.headers.get("authorization", "").startswith(
                "Bearer "
            )
            websocket = scope["type"] == "websocket"
            unsafe = websocket or scope.get("method") in ("POST", "PUT", "PATCH", "DELETE")
            if unsafe and not bearer and not request.headers.get("origin"):
                await self.reject(
                    scope, receive, send, 403, "A same-origin browser request is required."
                )
                return
            if path != LOGIN and not bearer:
                token = request.cookies.get(COOKIE, "")
                if not await asyncio.to_thread(self.database.signed_in, token, state["owner"]):
                    await self.reject(scope, receive, send, 401, "Sign in to Jarvis.")
                    return
        await self.app(scope, receive, send)

    @staticmethod
    async def reject(scope, receive, send, status: int, message: str):
        if scope["type"] == "websocket":
            await send({"type": "websocket.close", "code": 1008})
        else:
            await JSONResponse({"detail": message}, status_code=status)(scope, receive, send)


class SignIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    code: Annotated[str, StringConstraints(pattern=r"^[0-9]{6}$")]


class Capture(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)]
    request_id: UUID | None = None


ChatBody = TypeVar("ChatBody", bound=BaseModel)


def install_dashboard(
    app: FastAPI,
    settings: DashboardSettings,
    database: DashboardStore,
    chat_body: type[ChatBody],
    answer: Callable[[FastAPI, ChatBody, str], AsyncGenerator[str, None]],
    *,
    muse_bridge: bool = False,
    voice_capture: bool = False,
) -> None:
    attempts: defaultdict[str, deque[float]] = defaultdict(deque)

    @app.post(LOGIN)
    async def login(body: SignIn, request: Request, response: Response) -> dict[str, bool]:
        owner = request.state.owner
        now = monotonic()
        timestamps = attempts[owner]
        while timestamps and timestamps[0] <= now - 300:
            timestamps.popleft()
        if len(timestamps) >= 5:
            raise HTTPException(429, "Too many sign-in attempts. Try again in five minutes.")
        timestamps.append(now)
        current = time()
        step = matching_step(settings.secret, body.code, current)
        token = (
            await asyncio.to_thread(database.start_session, owner, step, current)
            if step is not None
            else None
        )
        if token is None:
            raise HTTPException(401, "Use a fresh six-digit code from your authenticator.")
        timestamps.clear()
        response.set_cookie(
            COOKIE,
            token,
            max_age=SESSION_SECONDS,
            httponly=True,
            samesite="strict",
            secure=owner != "local",
        )
        return {"signed_in": True}

    @app.post(f"{PREFIX}/logout")
    async def logout(request: Request, response: Response) -> dict[str, bool]:
        await asyncio.to_thread(
            database.sign_out, request.cookies.get(COOKIE, ""), request.state.owner
        )
        response.delete_cookie(
            COOKIE, httponly=True, secure=request.state.owner != "local", samesite="strict"
        )
        return {"signed_in": False}

    @app.get(f"{PREFIX}/state")
    async def dashboard_state(request: Request) -> dict:
        history, reminders, captures, approvals = await asyncio.gather(
            asyncio.to_thread(database.store.history, 30),
            asyncio.to_thread(database.reminders),
            asyncio.to_thread(database.recent_captures),
            asyncio.to_thread(database.pending_approvals, request.state.owner),
        )
        return {
            "history": history,
            "reminders": reminders,
            "captures": captures,
            "approvals": approvals,
            "muse_bridge": muse_bridge,
            "voice_capture": voice_capture,
        }

    @app.post(CAPTURE, status_code=201)
    async def save_capture(body: Capture, request: Request) -> dict[str, int]:
        owner = request.state.owner
        if authorization := request.headers.get("authorization"):
            if not authorization.startswith("Bearer ") or not await asyncio.to_thread(
                database.can_capture,
                authorization.removeprefix("Bearer "),
                owner,
            ):
                raise HTTPException(401, "Use a capture token enrolled for this device.")
        try:
            record = await asyncio.to_thread(
                database.capture, owner, body.text, str(body.request_id or uuid4())
            )
        except CaptureConflict as exc:
            raise HTTPException(409, str(exc)) from exc
        return {"id": record}

    async def socket_authorized(socket: WebSocket) -> bool:
        return await asyncio.to_thread(
            database.signed_in, socket.cookies.get(COOKIE, ""), socket.state.owner
        )

    @app.websocket(f"{PREFIX}/chat")
    async def chat_stream(socket: WebSocket) -> None:
        await socket.accept()
        try:
            raw = await asyncio.wait_for(socket.receive_text(), timeout=15)
            if len(raw) > 6_000_000:
                await socket.close(code=1009)
                return
            try:
                body = chat_body.model_validate_json(raw)
            except ValidationError:
                await socket.send_json(
                    {"type": "error", "message": "Enter a question and choose a supported image."}
                )
                await socket.close()
                return
            stream = answer(socket.app, body, socket.state.owner)
            next_check = 0.0
            async with aclosing(stream) as lines:
                async for line in lines:
                    if monotonic() >= next_check:
                        if not await socket_authorized(socket):
                            await socket.close(code=1008)
                            return
                        next_check = monotonic() + 2
                    await socket.send_text(line.rstrip("\n"))
            await socket.close()
        except TimeoutError:
            await socket.close(code=1008)
        except WebSocketDisconnect:
            return

    @app.websocket(f"{PREFIX}/reminders")
    async def reminder_stream(socket: WebSocket) -> None:
        await socket.accept()
        previous = None
        try:
            while await socket_authorized(socket):
                items = await asyncio.to_thread(database.reminders)
                if items != previous:
                    await socket.send_json({"type": "reminders", "items": items})
                    previous = items
                try:
                    message = await asyncio.wait_for(socket.receive(), timeout=2)
                except TimeoutError:
                    continue
                if message["type"] == "websocket.disconnect":
                    return
            await socket.close(code=1008)
        except WebSocketDisconnect:
            return

    @app.get("/")
    async def index(request: Request) -> FileResponse:
        if request.state.owner == "local":
            websocket = f"ws://{request.url.hostname}:{request.url.port or 80}"
        else:
            host = request.headers["x-forwarded-host"].lower().removesuffix(":443")
            websocket = f"wss://{host}"
        return FileResponse(
            settings.assets / "index.html",
            headers={
                "Content-Security-Policy": (
                    "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' data:; "
                    f"connect-src 'self' {websocket}; media-src 'self'; manifest-src 'self'; worker-src 'self'; "
                    "base-uri 'none'; form-action 'self'; frame-ancestors 'none'"
                ),
                "Referrer-Policy": "no-referrer",
                "X-Content-Type-Options": "nosniff",
            },
        )

    @app.get("/manifest.webmanifest")
    async def manifest() -> FileResponse:
        return FileResponse(
            settings.assets / "manifest.webmanifest", media_type="application/manifest+json"
        )

    @app.get("/sw.js")
    async def worker() -> FileResponse:
        return FileResponse(settings.assets / "sw.js", media_type="text/javascript")

    app.mount("/assets", StaticFiles(directory=settings.assets / "assets"))
    app.mount("/icons", StaticFiles(directory=settings.assets / "icons"))


async def publish_due(database: DashboardStore, client: httpx.AsyncClient, address: str) -> None:
    notices = {
        "briefing": ("Jarvis daily briefing", "Open Jarvis to see today's plan."),
        "weekly_review": ("Jarvis weekly review", "Open Jarvis to review your week."),
        "money_review": ("Jarvis reminder", "Open Jarvis to review a private reminder."),
    }
    for alarm in await asyncio.to_thread(database.pending_ntfy, time()):
        title, text = notices.get(
            alarm["kind"], ("Jarvis reminder", "Open Jarvis to review a due reminder.")
        )
        try:
            result = await client.post(
                address,
                content=text,
                headers={"Title": title},
            )
            result.raise_for_status()
        except httpx.HTTPError:
            return
        await asyncio.to_thread(database.delivered_ntfy, alarm["id"])


async def publish_reminders(database: DashboardStore, address: str) -> None:
    async with httpx.AsyncClient(timeout=5, trust_env=False) as client:
        while True:
            await publish_due(database, client, address)
            await asyncio.sleep(3)
