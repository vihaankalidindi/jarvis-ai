"""Keychain-backed bridge credentials and a loopback development option."""

import base64
import os
import secrets
import subprocess
import sys
from pathlib import Path

from core.federation.policy import BridgePolicy

from .dashboard_auth import KEYCHAIN, service_name
from .muse_store import BridgeStore
from .storage import Store


def service(directory: Path) -> str:
    return service_name(directory).replace(".dashboard.", ".muse.")


def keychain(args: list[str], command: str | None = None) -> subprocess.CompletedProcess[str]:
    try:
        return subprocess.run(
            [KEYCHAIN, *args],
            input=command,
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
    except subprocess.TimeoutExpired:
        raise ValueError("Unlock the Muse credentials in macOS Keychain and try again.") from None


def read_keychain(directory: Path, account: str) -> str | None:
    result = keychain(["find-generic-password", "-a", account, "-s", service(directory), "-w"])
    if result.returncode == 44:
        return None
    if result.returncode:
        raise ValueError("Could not read the Muse credential from macOS Keychain.")
    return result.stdout.strip()


def write_keychain(directory: Path, account: str, value: str, *, update: bool = True) -> str:
    flag = " -U" if update else ""
    command = f"add-generic-password{flag} -a {account} -s {service(directory)} -w {value}\n"
    result = keychain(["-i"], command)
    stored = read_keychain(directory, account)
    if stored is None or (
        update and (result.returncode or not secrets.compare_digest(stored, value))
    ):
        raise ValueError("Could not write the Muse credential to macOS Keychain.")
    return stored


def development() -> bool:
    return os.environ.get("JARVIS_MUSE_DEV") == "1"


def bridge_key(directory: Path, *, create: bool = False) -> bytes:
    if development():
        path = directory / "muse.key"
        if create and not path.exists():
            directory.mkdir(mode=0o700, parents=True, exist_ok=True)
            try:
                with os.fdopen(
                    os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb"
                ) as file:
                    file.write(secrets.token_bytes(32))
            except FileExistsError:
                pass
        try:
            return path.read_bytes()
        except FileNotFoundError:
            raise ValueError("Initialize the bridge encryption key first.") from None
    if sys.platform != "darwin":
        raise ValueError("Use macOS Keychain or JARVIS_MUSE_DEV=1 for a loopback-only test.")
    encoded = read_keychain(directory, "encryption")
    if encoded is None and create:
        candidate = base64.b64encode(secrets.token_bytes(32)).decode("ascii")
        encoded = write_keychain(directory, "encryption", candidate, update=False)
    if encoded is None:
        raise ValueError("Initialize the bridge key in Keychain or unlock the existing entry.")
    return base64.b64decode(encoded, validate=True)


def save_source_token(directory: Path, name: str, token: str) -> None:
    if not development():
        write_keychain(directory, "source-" + name, token)


def read_source_token(directory: Path, name: str) -> str | None:
    return None if development() else read_keychain(directory, "source-" + name)


def remove_source_token(directory: Path, name: str) -> None:
    if not development():
        result = keychain(
            ["delete-generic-password", "-a", "source-" + name, "-s", service(directory)]
        )
        if result.returncode not in (0, 44):
            raise ValueError("The grant was revoked. Remove its old Keychain entry from the Mac.")


def configured_bridge(store: Store) -> BridgeStore:
    directory = store.path.parent
    policy_path = Path(
        os.environ.get("JARVIS_MUSE_POLICY", str(directory / "muse-policy.json"))
    ).expanduser()
    return BridgeStore(store, bridge_key(directory), BridgePolicy.load(policy_path))
