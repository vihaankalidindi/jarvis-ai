import argparse
import base64
import binascii
import plistlib
import shutil
import sqlite3
import subprocess
import sys
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile

DATABASE = "jarvis.sqlite3"
SETTINGS = "config.json"
TOML = "jarvis.local.toml"
POLICY = "muse-policy.json"
BRIDGE = "bridge.key"
DASHBOARD = "dashboard-totp.key"
MEMBERS = {DATABASE, SETTINGS, TOML, POLICY, BRIDGE, DASHBOARD}


def snapshot(source: Path, destination: Path) -> None:
    with closing(sqlite3.connect(source.resolve().as_uri() + "?mode=ro", uri=True)) as live:
        with closing(sqlite3.connect(destination)) as copy:
            live.backup(copy)


def credentials(data: Path) -> dict[str, bytes]:
    """Collect server-only secrets for the encrypted archive, when present."""
    from server.dashboard_auth import read_secret
    from server.muse_keys import read_keychain

    result = {}
    if sys.platform == "darwin" or (data / DASHBOARD).is_file():
        secret = read_secret(data)
        if secret is not None:
            result[DASHBOARD] = base64.b32encode(secret)
    if (data / "muse.key").is_file():
        key = (data / "muse.key").read_bytes()
    elif sys.platform == "darwin":
        encoded = read_keychain(data, "encryption")
        try:
            key = base64.b64decode(encoded, validate=True) if encoded else None
        except binascii.Error:
            raise ValueError("The bridge key in Keychain is invalid.") from None
    else:
        key = None
    if key is not None:
        if len(key) != 32:
            raise ValueError("The bridge key is invalid.")
        result[BRIDGE] = key
    return result


def create(
    age: str,
    data: Path,
    recipient: str,
    destinations: list[Path],
    *,
    config: Path | None = None,
) -> list[Path]:
    if not recipient.startswith("age1"):
        raise ValueError("Use an age X25519 public recipient beginning with age1.")
    if not (data / DATABASE).is_file():
        raise ValueError(f"The data directory must contain {DATABASE}.")
    if config is not None and not config.is_file():
        raise ValueError("The selected TOML configuration is unavailable.")
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    name = f"jarvis-{stamp}.zip.age"
    outputs = []
    failures = []
    with TemporaryDirectory(prefix="jarvis-backup-") as scratch:
        work = Path(scratch)
        db = work / DATABASE
        packed = work / "snapshot.zip"
        encrypted = work / name
        snapshot(data / DATABASE, db)
        with ZipFile(packed, "x", compression=ZIP_DEFLATED) as archive:
            archive.write(db, DATABASE)
            for name in (SETTINGS, POLICY):
                if (data / name).is_file():
                    archive.write(data / name, name)
            if config is not None:
                archive.write(config, TOML)
            for name, value in credentials(data).items():
                archive.writestr(name, value)
        subprocess.run(
            [age, "-r", recipient, "-o", str(encrypted), str(packed)], check=True, timeout=180
        )
        for directory in destinations:
            try:
                output = directory / name
                with encrypted.open("rb") as source, output.open("xb") as target:
                    shutil.copyfileobj(source, target)
                outputs.append(output)
            except OSError as exc:
                failures.append(str(exc))
    if failures:
        completed = ", ".join(map(str, outputs)) or "none"
        raise OSError(f"Saved copies: {completed}. Unavailable destinations: {'; '.join(failures)}")
    return outputs


def restore(age: str, archive: Path, identity: Path, destination: Path) -> None:
    if destination.exists():
        raise ValueError("Choose a new restore directory to preserve your active server data.")
    with TemporaryDirectory(prefix="jarvis-restore-") as scratch:
        work = Path(scratch)
        packed = work / "snapshot.zip"
        subprocess.run(
            [age, "-d", "-i", str(identity), "-o", str(packed), str(archive)],
            check=True,
            timeout=180,
        )
        with ZipFile(packed) as bundle:
            names = bundle.namelist()
            if len(names) != len(set(names)) or not set(names) <= MEMBERS or DATABASE not in names:
                raise ValueError("The backup has unexpected files.")
            for name in names:
                with bundle.open(name) as source, (work / name).open("xb") as target:
                    shutil.copyfileobj(source, target)
        with closing(sqlite3.connect((work / DATABASE).as_uri() + "?mode=ro", uri=True)) as check:
            if check.execute("PRAGMA quick_check").fetchone() != ("ok",):
                raise ValueError("The restored database failed its integrity check.")
        with closing(sqlite3.connect(work / DATABASE)) as db, db:
            if db.execute("SELECT 1 FROM sqlite_master WHERE name='approvals'").fetchone():
                db.execute(
                    "UPDATE approvals SET status='expired',args='{}',summary='' WHERE status IN ('pending','running')"
                )
        destination.mkdir(mode=0o700, parents=True)
        for name in (DATABASE, SETTINGS, TOML, POLICY):
            if not (work / name).is_file():
                continue
            with (work / name).open("rb") as source, (destination / name).open("xb") as target:
                shutil.copyfileobj(source, target)
        restore_credentials(work, destination)


def restore_credentials(work: Path, destination: Path) -> None:
    """Import restored keys into the server's credential store without replacing keys."""
    import os

    if sys.platform == "darwin":
        from server.dashboard_auth import KEYCHAIN, read_secret, service_name
        from server.muse_keys import read_keychain, write_keychain

        if (work / BRIDGE).is_file():
            key = (work / BRIDGE).read_bytes()
            if len(key) != 32:
                raise ValueError("The backup has an invalid bridge key.")
            if read_keychain(destination, "encryption") is not None:
                raise ValueError("The restore destination already has a bridge key.")
            write_keychain(
                destination, "encryption", base64.b64encode(key).decode("ascii"), update=False
            )
        if (work / DASHBOARD).is_file():
            encoded = (work / DASHBOARD).read_text(encoding="ascii").strip()
            try:
                secret = base64.b32decode(encoded)
            except binascii.Error:
                raise ValueError("The backup has an invalid dashboard secret.") from None
            if len(secret) != 20:
                raise ValueError("The backup has an invalid dashboard secret.")
            if read_secret(destination) is not None:
                raise ValueError("The restore destination already has an authenticator.")
            command = f"add-generic-password -a totp -s {service_name(destination)} -w {encoded}\n"
            saved = subprocess.run(
                [KEYCHAIN, "-i"],
                input=command,
                capture_output=True,
                text=True,
                timeout=30,
                check=False,
            )
            if saved.returncode or read_secret(destination) is None:
                raise ValueError("Could not restore the authenticator to macOS Keychain.")
    else:
        # Development credentials stay restricted to loopback. Normal deployments use Keychain.
        for member, target in ((BRIDGE, "muse.key"), (DASHBOARD, DASHBOARD)):
            if (work / member).is_file():
                with os.fdopen(
                    os.open(destination / target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb"
                ) as out:
                    out.write((work / member).read_bytes())


def launch_agent(args: argparse.Namespace) -> None:
    project = Path.cwd()
    age = shutil.which(args.age)
    if age is None:
        raise ValueError("Install age before creating the launch agent.")
    command = [
        sys.executable,
        "-m",
        "scripts.backup",
        "--age",
        age,
        "create",
        "--data",
        str(args.data.resolve()),
        "--recipient",
        args.recipient,
    ]
    if args.config is not None:
        command.extend(["--config", str(args.config.resolve())])
    for disk in args.destination:
        command.extend(["--destination", str(disk.resolve())])
    with args.plist.open("xb") as file:
        plistlib.dump(
            {
                "Label": "local.jarvis.backup",
                "ProgramArguments": command,
                "WorkingDirectory": str(project),
                "StartCalendarInterval": {"Hour": 2, "Minute": 0},
                "StandardOutPath": str(args.data.resolve() / "backup.log"),
                "StandardErrorPath": str(args.data.resolve() / "backup-error.log"),
            },
            file,
        )


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Back up or restore your local Jarvis database and config."
    )
    parser.add_argument("--age", default="age")
    actions = parser.add_subparsers(dest="action", required=True)
    for name in ("create", "launchd"):
        scheduled = actions.add_parser(name)
        scheduled.add_argument("--data", type=Path, default=Path("data"))
        scheduled.add_argument("--recipient", required=True)
        scheduled.add_argument("--destination", type=Path, action="append", required=True)
        scheduled.add_argument(
            "--config", type=Path, help="Include your private TOML configuration."
        )
        if name == "launchd":
            scheduled.add_argument("--plist", type=Path, required=True)
    unpack = actions.add_parser("restore")
    unpack.add_argument("--archive", type=Path, required=True)
    unpack.add_argument("--identity", type=Path, required=True)
    unpack.add_argument("--to", type=Path, required=True)
    args = parser.parse_args()
    try:
        if args.action == "create":
            for path in create(
                args.age, args.data, args.recipient, args.destination, config=args.config
            ):
                print(path)
        elif args.action == "restore":
            restore(args.age, args.archive, args.identity, args.to)
            print(f"Restored Jarvis data to {args.to}")
        else:
            launch_agent(args)
            print(f"Saved launch agent {args.plist}")
        return 0
    except (OSError, ValueError, sqlite3.Error, subprocess.SubprocessError) as exc:
        print(f"Backup operation failed. {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
