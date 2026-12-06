"""Local dashboard credentials and RFC 6238 verification."""

import base64
import hashlib
import hmac
import os
import secrets
import subprocess
import sys
from pathlib import Path

STEP = 30
KEYCHAIN = "/usr/bin/security"


def totp(secret: bytes, step: int) -> str:
    digest = hmac.digest(secret, step.to_bytes(8, "big"), "sha1")
    offset = digest[-1] & 15
    value = int.from_bytes(digest[offset : offset + 4], "big") & 0x7FFFFFFF
    return f"{value % 1_000_000:06d}"


def matching_step(secret: bytes, code: str, now: float) -> int | None:
    current = int(now) // STEP
    for step in (current, current - 1, current + 1):
        if step >= 0 and hmac.compare_digest(totp(secret, step), code):
            return step
    return None


def service_name(data_dir: Path) -> str:
    fingerprint = hashlib.sha256(os.fsencode(data_dir.resolve())).hexdigest()[:16]
    return f"org.jarvis.dashboard.{fingerprint}"


def read_secret(data_dir: Path) -> bytes | None:
    if os.environ.get("JARVIS_DASHBOARD_DEV") == "1":
        try:
            encoded = (data_dir / "dashboard-totp.key").read_text(encoding="ascii").strip()
        except FileNotFoundError:
            return None
    elif sys.platform == "darwin":
        result = subprocess.run(
            [KEYCHAIN, "find-generic-password", "-a", "totp", "-s", service_name(data_dir), "-w"],
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
        if result.returncode == 44:
            return None
        if result.returncode:
            raise ValueError("Could not read the Jarvis authenticator from macOS Keychain.")
        encoded = result.stdout.strip()
    else:
        raise ValueError(
            "Use macOS Keychain or enable loopback development with JARVIS_DASHBOARD_DEV=1."
        )
    try:
        secret = base64.b32decode(encoded)
    except ValueError as exc:
        raise ValueError("The Jarvis authenticator is invalid.") from exc
    if len(secret) != 20:
        raise ValueError("The Jarvis authenticator is invalid.")
    return secret


def enroll(data_dir: Path) -> str:
    if read_secret(data_dir) is not None:
        raise ValueError("An authenticator is already enrolled for this data directory.")
    encoded = base64.b32encode(secrets.token_bytes(20)).decode("ascii")
    if os.environ.get("JARVIS_DASHBOARD_DEV") == "1":
        data_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
        path = data_dir / "dashboard-totp.key"
        with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as handle:
            handle.write(encoded + "\n")
    else:
        # The interactive CLI keeps the secret out of the process argument list.
        command = f"add-generic-password -a totp -s {service_name(data_dir)} -w {encoded}\n"
        result = subprocess.run(
            [KEYCHAIN, "-i"],
            input=command,
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
        if result.returncode or read_secret(data_dir) is None:
            raise ValueError("Could not enroll the Jarvis authenticator in macOS Keychain.")
    return encoded
