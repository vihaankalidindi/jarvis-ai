"""Initialize and manage the local Muse bridge from the server terminal."""

import argparse
import os
import subprocess

from core.config import config_path, read_settings
from core.federation.broker import DataBroker, render_wants

from .__main__ import apply_legacy_environment
from .muse_keys import bridge_key, configured_bridge, remove_source_token, save_source_token
from .muse_store import BridgeStore
from .storage import Store


def main() -> None:
    parser = argparse.ArgumentParser(description="Manage the local Jarvis Muse Bridge.")
    actions = parser.add_subparsers(dest="action", required=True)
    actions.add_parser("init", help="Initialize the bridge encryption key and tables.")
    issue = actions.add_parser("issue", help="Enroll a source and print its scoped token once.")
    issue.add_argument("name")
    issue.add_argument("--kind", choices=("muse", "manual"), default="muse")
    issue.add_argument(
        "--write", default="", help="Comma-separated write scopes. Defaults to no writes."
    )
    issue.add_argument(
        "--read", default="", help="Comma-separated read scopes. Defaults to no reads."
    )
    issue.add_argument(
        "--tasks", action="store_true", help="Allow claims of separately approved tasks."
    )
    issue.add_argument(
        "--financial-reads", action="store_true", help="Allow financial record types in --read."
    )
    for action in ("rotate", "revoke", "resume", "wants"):
        actions.add_parser(action).add_argument("name")
    forget = actions.add_parser("forget")
    forget.add_argument("name")
    forget.add_argument(
        "--confirm", required=True, help="Repeat the source name to confirm deletion."
    )
    args = parser.parse_args()
    try:
        base = read_settings(config_path(os.environ))
        apply_legacy_environment(base.with_environment(os.environ).data_dir)
        directory = base.with_environment(os.environ).data_dir
        store = Store(directory / "jarvis.sqlite3")
        if args.action == "init":
            BridgeStore(store, bridge_key(directory, create=True))
            print("Muse Bridge initialized.")
            return
        bridge = configured_bridge(store)

        def persist(token: str) -> None:
            save_source_token(directory, args.name, token)

        if args.action == "issue":
            print(
                bridge.issue(
                    args.name,
                    args.kind,
                    set(filter(None, args.write.split(","))),
                    set(filter(None, args.read.split(","))),
                    tasks=args.tasks,
                    financial_reads=args.financial_reads,
                    save_token=persist,
                )
            )
        elif args.action == "rotate":
            print(bridge.rotate(args.name, persist))
        elif args.action == "revoke":
            bridge.revoke(args.name)
            remove_source_token(directory, args.name)
            print("Source credential revoked.")
        elif args.action == "resume":
            bridge.resume(args.name, "local")
            print("Source resumed.")
        elif args.action == "forget":
            if args.confirm != args.name:
                parser.error("--confirm must match the source name.")
            bridge.forget(args.name)
            remove_source_token(directory, args.name)
            print("Source rows and credentials removed. Audit receipts remain.")
        else:
            grant = bridge.source(args.name)
            data = DataBroker(bridge).wants(grant.writes, readable=grant.writes)
            output = directory / "docs" / "MUSE_WANTS.md"
            output.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            fd = os.open(
                output, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | getattr(os, "O_NOFOLLOW", 0), 0o600
            )
            with os.fdopen(fd, "w", encoding="utf-8") as report:
                report.write(render_wants(grant.name, data))
            print(output)
    except (OSError, ValueError, subprocess.TimeoutExpired) as exc:
        parser.exit(1, f"{exc}\n")


if __name__ == "__main__":
    main()
