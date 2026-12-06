"""Provision local authenticator and device credentials from the server terminal."""

import argparse
import ipaddress
import os
import subprocess
from urllib.parse import urlencode

from core.config import ConfigurationError, config_path, read_settings

from .__main__ import apply_legacy_environment
from .access import TAILNET_IPV4, TAILNET_IPV6
from .dashboard_auth import enroll
from .dashboard_store import DashboardStore
from .storage import Store


def device(value: str) -> str:
    if value == "local":
        return value
    try:
        address = ipaddress.ip_address(value)
    except ValueError:
        raise argparse.ArgumentTypeError("Enter this device's Tailscale IP address.") from None
    if address not in TAILNET_IPV4 and address not in TAILNET_IPV6:
        raise argparse.ArgumentTypeError("Enter this device's Tailscale IP address.")
    return str(address)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Manage Jarvis dashboard credentials on the server."
    )
    choices = parser.add_subparsers(dest="action", required=True)
    choices.add_parser("enroll", help="Create the first authenticator for this server.")
    for action in ("capture-token", "revoke-capture", "revoke-sessions"):
        choices.add_parser(action).add_argument("device", type=device)
    args = parser.parse_args()
    try:
        base = read_settings(config_path(os.environ))
        apply_legacy_environment(base.with_environment(os.environ).data_dir)
        directory = base.with_environment(os.environ).data_dir
        if args.action == "enroll":
            secret = enroll(directory)
            uri = urlencode({"secret": secret, "issuer": "Jarvis"})
            print(f"Authenticator setup key: {secret}")
            print(f"otpauth://totp/Jarvis?{uri}")
            return
        database = DashboardStore(Store(directory / "jarvis.sqlite3"))
        if args.action == "capture-token":
            print(database.issue_capture_token(args.device))
        elif args.action == "revoke-capture":
            print(f"Revoked {database.revoke_capture_tokens(args.device)} capture tokens.")
        else:
            print(f"Revoked {database.revoke_sessions(args.device)} browser sessions.")
    except (ConfigurationError, ValueError, OSError, subprocess.TimeoutExpired) as exc:
        parser.exit(1, f"{exc}\n")


if __name__ == "__main__":
    main()
