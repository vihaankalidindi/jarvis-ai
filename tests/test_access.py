import unittest

import httpx

from server.access import LocalAccess, Tailnet
from server.api import create_app

HOST = "jarvis.example.ts.net"
DEVICES = frozenset({"100.90.0.1", "100.90.0.2"})
TAILNET = Tailnet(HOST, "owner@example.com", DEVICES)


def forwarded(device):
    return {
        "x-forwarded-host": HOST,
        "x-forwarded-for": device,
        "x-forwarded-proto": "https",
        "tailscale-user-login": TAILNET.login,
    }


class AccessTests(unittest.IsolatedAsyncioTestCase):
    async def test_requires_proxy_identity_for_remote_host(self):
        app = create_app(tailnet=TAILNET)
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url=f"https://{HOST}") as client:
            for device in DEVICES:
                self.assertEqual((await client.get("/healthz", headers=forwarded(device))).status_code, 200)
            self.assertEqual((await client.get("/healthz")).status_code, 403)
            self.assertEqual((await client.get("/healthz", headers=forwarded("100.90.0.3"))).status_code, 403)
            self.assertEqual((await client.get("/healthz", headers={**forwarded("100.90.0.1"),
                "origin": "https://example.com"})).status_code, 403)

    async def test_rate_limit_is_per_device(self):
        app = LocalAccess(create_app(tailnet=TAILNET), tailnet=TAILNET, requests_per_minute=1)
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url=f"https://{HOST}") as client:
            for status in (200, 429):
                self.assertEqual((await client.get("/healthz", headers=forwarded("100.90.0.1"))).status_code, status)
            self.assertEqual((await client.get("/healthz", headers=forwarded("100.90.0.2"))).status_code, 200)

    async def test_proxy_headers_from_a_nonlocal_peer_are_ignored(self):
        app = create_app(tailnet=TAILNET)
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app, client=("192.0.2.12", 5000)), base_url=f"https://{HOST}",
        ) as client:
            self.assertEqual((await client.get("/healthz", headers=forwarded("100.90.0.1"))).status_code, 403)
