"""Install the user-scoped runtime and supervise the native Jarvis app's local services."""

import base64
import hashlib
import json
import os
import shutil
import signal
import socket
import subprocess
import sys
from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic, sleep
from urllib.error import URLError
from urllib.request import ProxyHandler, build_opener

MODEL = "qwen3:8b"
EMBED_MODEL = "nomic-embed-text"
OLLAMA_DOWNLOAD = "https://github.com/ollama/ollama/releases/download/v0.40.19/ollama-darwin.tgz"
OLLAMA_SHA256 = "c335802128e9ac33fc0599fa9da661c3d44fbe0dc0176bb6a2f4134386205942"
LOCAL_HTTP = build_opener(ProxyHandler({}))


class Stopped(Exception):
    pass


def stop(_signal, _frame):
    raise Stopped


def write_file(path: Path, value: str) -> None:
    draft = path.with_suffix(".tmp")
    draft.write_text(value + "\n", encoding="utf-8")
    draft.replace(path)


def local_json(port: int, path: str):
    with LOCAL_HTTP.open(f"http://127.0.0.1:{port}{path}", timeout=2) as response:
        return json.load(response)


def choose_ports() -> tuple[int, int]:
    with ExitStack() as stack:
        ports = []
        for preferred in (8765, 11435):
            listener = stack.enter_context(socket.socket())
            try:
                listener.bind(("127.0.0.1", preferred))
            except OSError:
                listener.bind(("127.0.0.1", 0))
            ports.append(listener.getsockname()[1])
    return ports[0], ports[1]


class Runtime:
    def __init__(self, support: Path, session: Path, source: Path):
        self.support = support
        self.session = session
        self.source = source
        active_file = support / "active-data"
        data_dir = support / "data"
        if active_file.is_file():
            selected = Path(active_file.read_text(encoding="utf-8").strip()).resolve()
            restores = (support / "restores").resolve()
            if selected == data_dir.resolve() or (
                selected.parent == restores and (selected / "jarvis.sqlite3").is_file()
            ):
                data_dir = selected
        digest = hashlib.sha256()
        digest.update(sys.version.encode())
        for name in ("requirements.txt", "requirements-voice.txt"):
            digest.update((source / name).read_bytes())
        digest.update((source / "requirements-package.txt").read_bytes())
        self.venv = support / "runtime" / f"venv-{digest.hexdigest()[:12]}"
        self.python = self.venv / "bin" / "python"
        self.children = []
        self.env = {
            **os.environ,
            "PYTHONDONTWRITEBYTECODE": "1",
            "PYTHONNOUSERSITE": "1",
            "PYTHONUNBUFFERED": "1",
            "JARVIS_SETUP_APP": "1",
            "JARVIS_DATA_DIR": str(data_dir),
            "JARVIS_SUPPORT_DIR": str(support),
            "JARVIS_SESSION_DIR": str(session),
            "JARVIS_AGE_BIN": str(source / "bin" / "age"),
            "JARVIS_AGE_KEYGEN_BIN": str(source / "bin" / "age-keygen"),
            "JARVIS_VOICE_DIR": str(support / "voice"),
            "JARVIS_DASHBOARD": "1",
            "JARVIS_MEMORY": "1",
            "JARVIS_MUSE": "1",
            "JARVIS_MUSE_INBOX": str(support / "inbox"),
            "JARVIS_ALLOW_FREE_CLOUD": "0",
            "OLLAMA_NO_CLOUD": "1",
            "OLLAMA_NOPRUNE": "1",
            "OLLAMA_NUM_PARALLEL": "1",
            "TERM": "dumb",
        }
        for name in (
            "JARVIS_CONFIG",
            "JARVIS_MESSAGES",
            "JARVIS_MAC_APPS",
            "JARVIS_SHORTCUTS",
            "JARVIS_HOME_SHORTCUTS",
            "JARVIS_DISABLED_TOOLS",
            "JARVIS_FAST_MODEL",
            "JARVIS_PLANNING_MODEL",
            "JARVIS_TAILNET_HOST",
            "JARVIS_TAILNET_LOGIN",
            "JARVIS_CODE_MODEL",
            "JARVIS_VISION_MODEL",
            "JARVIS_TAILNET_DEVICES",
            "JARVIS_TAILNET_ENABLED",
        ):
            self.env.pop(name, None)
        knowledge = support / "knowledge-folder"
        if knowledge.is_file():
            folder = Path(knowledge.read_text(encoding="utf-8").strip()).expanduser()
            if folder.is_dir():
                self.env["JARVIS_FILE_ROOTS"] = str(folder.resolve())

    def status(self, message: str) -> None:
        write_file(self.session / "status", message)
        print(message, flush=True)

    def spawn(self, argv, *, log=None) -> subprocess.Popen:
        process = subprocess.Popen(
            argv, cwd=self.source, env=self.env, stdout=log, stderr=subprocess.STDOUT
        )
        self.children.append(process)
        return process

    def run(self, argv, error: str) -> None:
        process = self.spawn(argv)
        if process.wait():
            raise RuntimeError(error)

    def cleanup(self) -> None:
        for child in reversed(self.children):
            if child.poll() is None:
                child.terminate()
        for child in reversed(self.children):
            try:
                child.wait(timeout=8)
            except subprocess.TimeoutExpired:
                child.kill()
                child.wait()

    def install_python_dependencies(self) -> None:
        marker = self.venv / ".jarvis-ready"
        if marker.is_file() and self.python.is_file():
            return
        self.status("Installing Jarvis and speech dependencies")
        self.run(
            [sys.executable, "-m", "venv", str(self.venv)],
            "Could not prepare the Python environment.",
        )
        self.env["PIP_CONFIG_FILE"] = os.devnull
        self.run(
            [
                self.python,
                "-m",
                "pip",
                "--disable-pip-version-check",
                "install",
                "--no-cache-dir",
                "--index-url",
                "https://pypi.org/simple",
                "--no-input",
                "--only-binary=:all:",
                "-r",
                "requirements.txt",
                "-r",
                "requirements-voice.txt",
                "-r",
                "requirements-package.txt",
            ],
            "Could not install the Python packages. See the setup log for details.",
        )
        marker.touch()

    def install_voice(self) -> None:
        certificate = subprocess.check_output(
            [self.python, "-c", "import certifi; print(certifi.where())"],
            cwd=self.source,
            env=self.env,
            text=True,
        ).strip()
        self.env["SSL_CERT_FILE"] = certificate
        self.status("Checking local speech models")
        self.run(
            [self.python, "-m", "scripts.install_voice", self.env["JARVIS_VOICE_DIR"]],
            "Could not download the local speech models. Choose Set Up & Start to retry.",
        )

    def install_apple_bridge(self) -> None:
        bundled = self.source / "bin" / "jarvis-automation"
        if bundled.is_file() and os.access(bundled, os.X_OK):
            self.env["JARVIS_APPLE_BRIDGE"] = str(bundled)
            return
        compiler = shutil.which("swiftc")
        if compiler is None:
            self.status("Install Apple's Command Line Tools to enable Calendar and Reminders")
            return
        bridge = self.support / "runtime" / "jarvis-automation"
        if not bridge.is_file():
            self.status("Preparing approved Mac automations")
            self.run(
                [
                    compiler,
                    "-swift-version",
                    "5",
                    "-parse-as-library",
                    "-target",
                    "arm64-apple-macos14.0",
                    "clients/macos/AutomationBridge.swift",
                    "-Xlinker",
                    "-sectcreate",
                    "-Xlinker",
                    "__TEXT",
                    "-Xlinker",
                    "__info_plist",
                    "-Xlinker",
                    "clients/macos/AutomationBridge-Info.plist",
                    "-o",
                    str(bridge),
                ],
                "Could not build Mac automation. Install Xcode Command Line Tools, then retry.",
            )
        self.env["JARVIS_APPLE_BRIDGE"] = str(bridge)

    def ollama(self) -> Path:
        directory = self.support / "runtime" / "ollama-0.40.19"
        for path in (
            Path("/Applications/Ollama.app/Contents/Resources/ollama"),
            Path.home() / "Applications/Ollama.app/Contents/Resources/ollama",
            Path("/opt/homebrew/bin/ollama"),
            Path("/usr/local/bin/ollama"),
            *directory.rglob("ollama"),
        ):
            if path.is_file() and os.access(path, os.X_OK):
                return path

        self.status("Downloading Ollama for Apple silicon")
        with TemporaryDirectory(prefix="ollama-download-", dir=directory.parent) as temporary:
            work = Path(temporary)
            archive = work / "ollama.tgz"
            payload = work / "payload"
            payload.mkdir()
            self.run(
                [
                    "/usr/bin/curl",
                    "--fail",
                    "--location",
                    "--show-error",
                    "--retry",
                    "2",
                    "--connect-timeout",
                    "20",
                    "--proto",
                    "=https",
                    "--proto-redir",
                    "=https",
                    "--output",
                    str(archive),
                    OLLAMA_DOWNLOAD,
                ],
                "Could not download Ollama. Check your internet connection and retry.",
            )
            with archive.open("rb") as stream:
                if hashlib.file_digest(stream, "sha256").hexdigest() != OLLAMA_SHA256:
                    raise RuntimeError("The Ollama download did not match its release checksum.")
            self.run(["/usr/bin/tar", "-xzf", archive, "-C", payload], "Could not unpack Ollama.")
            binary = next(
                (
                    path
                    for path in payload.rglob("ollama")
                    if path.is_file() and os.access(path, os.X_OK)
                ),
                None,
            )
            if binary is None:
                raise RuntimeError("The Ollama release did not contain its executable.")
            relative = binary.relative_to(payload)
            payload.rename(directory)
            return directory / relative

    def wait_ready(self, process: subprocess.Popen, port: int, path: str, name: str) -> None:
        deadline = monotonic() + 40
        while monotonic() < deadline and process.poll() is None:
            try:
                if isinstance(local_json(port, path), dict):
                    return
            except (OSError, URLError, ValueError):
                pass
            sleep(0.2)
        raise RuntimeError(f"{name} could not start. Open the logs to see why.")

    def tailscale_command(self) -> str | None:
        return next(
            (
                str(path)
                for path in (
                    shutil.which("tailscale"),
                    Path("/opt/homebrew/bin/tailscale"),
                    Path("/usr/local/bin/tailscale"),
                    Path("/Applications/Tailscale.app/Contents/MacOS/Tailscale"),
                )
                if path and Path(path).is_file() and os.access(path, os.X_OK)
            ),
            None,
        )

    def configure_tailnet(self, port: int) -> None:
        marker = self.support / "tailnet-serve"
        config = Path(self.env["JARVIS_DATA_DIR"]) / "config.json"
        try:
            settings = json.loads(config.read_text(encoding="utf-8")) if config.is_file() else {}
        except (OSError, ValueError):
            settings = {}
        enabled = settings.get("JARVIS_TAILNET_ENABLED") == "1"
        command = self.tailscale_command()
        if not command:
            write_file(
                self.session / "tailnet-status",
                "Install and sign in to Tailscale on this Mac to enable private access."
                if enabled
                else "Off",
            )
            return
        if not enabled:
            if marker.is_file():
                try:
                    result = subprocess.run(
                        [command, "serve", "--https=443", "off"],
                        capture_output=True,
                        text=True,
                        timeout=20,
                        check=False,
                    )
                except (OSError, subprocess.SubprocessError):
                    write_file(
                        self.session / "tailnet-status",
                        "Could not turn off the previous Jarvis Tailscale Serve route.",
                    )
                    return
                if result.returncode == 0:
                    marker.unlink(missing_ok=True)
                    write_file(self.session / "tailnet-status", "Off")
                else:
                    write_file(
                        self.session / "tailnet-status",
                        "Could not turn off the previous Jarvis Tailscale Serve route.",
                    )
            else:
                write_file(self.session / "tailnet-status", "Off")
            return
        try:
            result = subprocess.run(
                [command, "serve", "--bg", "--https=443", f"http://127.0.0.1:{port}"],
                capture_output=True,
                text=True,
                timeout=30,
                check=False,
            )
        except (OSError, subprocess.SubprocessError):
            write_file(
                self.session / "tailnet-status",
                "Tailscale could not start private access. Jarvis remains available on this Mac.",
            )
            return
        if result.returncode:
            write_file(
                self.session / "tailnet-status",
                "Could not start Tailscale Serve. Check that Tailscale is signed in and your device is connected.",
            )
            print(result.stderr[-1000:], flush=True)
        else:
            write_file(marker, str(port))
            write_file(
                self.session / "tailnet-status",
                f"Private access enabled: https://{settings.get('JARVIS_TAILNET_HOST')}",
            )

    def start(self) -> None:
        self.install_python_dependencies()
        self.install_voice()
        self.install_apple_bridge()
        from server.dashboard_auth import enroll, read_secret
        from server.muse_keys import bridge_key, configured_bridge
        from server.storage import Store

        data_dir = Path(self.env["JARVIS_DATA_DIR"])
        self.status("Preparing private connections")
        data_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
        (self.support / "inbox").mkdir(mode=0o700, parents=True, exist_ok=True)
        bridge_key(data_dir, create=True)
        configured_bridge(Store(data_dir / "jarvis.sqlite3"))
        secret = read_secret(data_dir)
        if secret is None:
            self.status("Creating your local dashboard sign-in")
            key = enroll(data_dir)
        else:
            key = base64.b32encode(secret).decode("ascii")
        write_file(self.session / "authenticator-key", key)
        ollama = self.ollama()
        port, ollama_port = choose_ports()
        self.env.update(
            JARVIS_PORT=str(port),
            JARVIS_OLLAMA_PORT=str(ollama_port),
            OLLAMA_HOST=f"127.0.0.1:{ollama_port}",
        )
        # Ollama normally stores downloaded models in ~/.ollama/models. Reuse that cache.
        self.env.pop("OLLAMA_MODELS", None)
        self.status("Starting private Ollama")
        with (self.session / "ollama.log").open("wb") as log:
            inference = self.spawn([ollama, "serve"], log=log)
        self.wait_ready(inference, ollama_port, "/api/version", "Ollama")
        models = local_json(ollama_port, "/api/tags").get("models", [])
        if not any(model.get("name") == MODEL for model in models):
            self.status("Downloading qwen3:8b. The first download is about 5.2 GB.")
            self.run(
                [ollama, "pull", MODEL],
                "Could not download qwen3:8b. Choose Set Up & Start to retry.",
            )
        if not any(model.get("name") == EMBED_MODEL for model in models):
            self.status("Downloading the local memory search model")
            self.run(
                [ollama, "pull", EMBED_MODEL],
                "Could not download the local memory model. Retry setup.",
            )

        self.status("Starting Jarvis")
        with (self.session / "server.log").open("wb") as log:
            server = self.spawn([self.python, "-m", "server"], log=log)
        self.wait_ready(server, port, "/healthz", "Jarvis")
        self.configure_tailnet(port)
        write_file(self.session / "ready", str(port))
        self.status(f"Jarvis is ready at http://127.0.0.1:{port}")
        while server.poll() is None and inference.poll() is None:
            sleep(0.5)
        failed = "Ollama" if inference.poll() is not None else "Jarvis"
        raise RuntimeError(f"{failed} stopped. Choose Set Up & Start to get running again.")

    def use(self, operation: str) -> None:
        port = int((self.session / "ready").read_text(encoding="utf-8"))
        self.env["JARVIS_PORT"] = str(port)
        args = [str(self.python), "-m"]
        if operation == "listen":
            args.append("clients.voice")
        elif operation == "open":
            os.execve("/usr/bin/open", ["/usr/bin/open", f"http://127.0.0.1:{port}"], self.env)
        elif operation == "test":
            args.extend(
                ("clients.terminal", "--intent", "fast", "Say hello in a single short sentence.")
            )
        else:
            raise ValueError("Unknown setup operation.")
        os.chdir(self.source)
        os.execve(self.python, args, self.env)


def main() -> int:
    support, session, operation = sys.argv[1:]
    runtime = Runtime(Path(support), Path(session), Path(__file__).resolve().with_name("jarvis"))
    if operation != "start":
        runtime.use(operation)
        return 0
    for signum in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
        signal.signal(signum, stop)
    try:
        runtime.start()
    except Stopped:
        runtime.status("Jarvis stopped.")
        return 0
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
        runtime.status(str(exc))
        return 1
    finally:
        runtime.cleanup()
    return 0


if __name__ == "__main__":
    sys.exit(main())
