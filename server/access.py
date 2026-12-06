import ipaddress
import os
from collections import defaultdict, deque
from dataclasses import dataclass
from time import monotonic
from urllib.parse import urlsplit

from starlette.datastructures import Headers, MutableHeaders
from starlette.exceptions import HTTPException
from starlette.responses import JSONResponse

TAILNET_IPV4 = ipaddress.ip_network("100.64.0.0/10")
TAILNET_IPV6 = ipaddress.ip_network("fd7a:115c:a1e0::/48")


@dataclass(frozen=True)
class Tailnet:
    host: str
    login: str
    devices: frozenset[str]

    @classmethod
    def configured(cls) -> "Tailnet | None":
        host = os.environ.get("JARVIS_TAILNET_HOST", "").lower().strip()
        if not host:
            return None
        login = os.environ.get("JARVIS_TAILNET_LOGIN", "")
        devices = frozenset(
            str(ipaddress.ip_address(value.strip())) for value in os.environ.get("JARVIS_TAILNET_DEVICES", "").split(",")
            if value.strip()
        )
        if not host.endswith(".ts.net") or "/" in host or ":" in host or not login or not devices:
            raise ValueError("Configure an HTTPS tailnet host, the allowed Tailscale login, and device IPs.")
        for device in devices:
            address = ipaddress.ip_address(device)
            if address not in TAILNET_IPV4 and address not in TAILNET_IPV6:
                raise ValueError("JARVIS_TAILNET_DEVICES must contain Tailscale device addresses.")
        return cls(host, login, devices)


class LocalAccess:
    def __init__(self, app, *, tailnet: Tailnet | None = None, requests_per_minute: int = 60):
        self.app = app
        self.tailnet = tailnet
        self.limit = requests_per_minute
        self.requests: defaultdict[str, deque[float]] = defaultdict(deque)
        self.socket_sessions: set[tuple[str, str]] = set()

    def owner(self, scope, headers: Headers) -> str | None:
        if not scope.get("client") or scope["client"][0] not in ("127.0.0.1", "::1"):
            return None
        host = headers.get("host", "").lower().split(":")[0]
        forwarded = headers.get("x-forwarded-for")
        login = headers.get("tailscale-user-login")
        proto = headers.get("x-forwarded-proto")
        if forwarded is None and login is None and proto is None and host in ("127.0.0.1", "localhost"):
            return "local"
        if not self.tailnet or login != self.tailnet.login or proto != "https":
            return None
        forwarded_host = headers.get("x-forwarded-host", "").lower().removesuffix(":443")
        if forwarded_host != self.tailnet.host or forwarded not in self.tailnet.devices:
            return None
        return forwarded

    async def __call__(self, scope, receive, send):
        kind = scope["type"]
        if kind not in ("http", "websocket"):
            await self.app(scope, receive, send)
            return
        headers = Headers(scope=scope)
        owner = self.owner(scope, headers)
        socket_session = (owner, scope["path"])
        status = 403 if owner is None else 0
        if origin := headers.get("origin"):
            try:
                scheme = "http" if owner == "local" else "https"
                default_port = 80 if owner == "local" else 443
                host = headers.get("host", "") if owner == "local" else headers.get("x-forwarded-host", "")
                expected = urlsplit(f"{scheme}://{host}")
                parsed = urlsplit(origin)
                if (
                    parsed.scheme != scheme or parsed.hostname != expected.hostname
                    or (parsed.port or default_port) != (expected.port or default_port)
                    or parsed.username is not None or parsed.path or parsed.query or parsed.fragment
                ):
                    status = 403
            except ValueError:
                status = 403
        if kind == "http" and scope["method"] in ("POST", "PUT", "PATCH", "DELETE"):
            content_type = headers.get("content-type", "").split(";")[0].strip().lower()
            if content_type != "application/json":
                status = status or 415
            size = headers.get("content-length", "")
            if size and (not size.isdecimal() or len(size) > 8 or int(size) > 6_000_000):
                status = status or 413
        if not status:
            now = monotonic()
            timestamps = self.requests[owner]
            while timestamps and timestamps[0] <= now - 60:
                timestamps.popleft()
            if len(timestamps) >= self.limit or (kind == "websocket" and socket_session in self.socket_sessions):
                status = 429
            else:
                timestamps.append(now)
        if status:
            if kind == "websocket":
                await send({"type": "websocket.close", "code": 1008})
            else:
                await JSONResponse({"detail": "This device or request is currently unavailable."}, status_code=status)(scope, receive, send)
            return
        scope.setdefault("state", {})["owner"] = owner
        if kind != "websocket":
            total = 0

            async def bounded_receive():
                nonlocal total
                part = await receive()
                total += len(part.get("body", b""))
                if total > 6_000_000:
                    raise HTTPException(413, "Request body is too large.")
                return part

            async def no_cache(message):
                if message["type"] == "http.response.start":
                    MutableHeaders(scope=message)["cache-control"] = "no-store"
                await send(message)

            await self.app(scope, bounded_receive, no_cache)
            return
        self.socket_sessions.add(socket_session)
        try:
            await self.app(scope, receive, send)
        finally:
            self.socket_sessions.discard(socket_session)
