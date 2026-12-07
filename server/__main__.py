import json
import os
from importlib.util import find_spec
from pathlib import Path

import uvicorn

from core.config import ConfigurationError, config_path, read_settings

from .access import Tailnet
from .api import create_app
from .dashboard import DashboardSettings
from .mac_actions import MacActions
from .memory import Memory
from .muse_inbox import Inbox
from .muse_keys import configured_bridge, development as muse_development
from .tools import Toolbox


def apply_legacy_environment(data_dir: Path) -> None:
    path = data_dir / "config.json"
    if not path.is_file():
        return
    try:
        values = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise ConfigurationError("Could not read the legacy config.json file.") from None
    if not isinstance(values, dict):
        raise ConfigurationError("The legacy config.json file must contain an object.")
    for name, value in values.items():
        if name.startswith("JARVIS_") and name != "JARVIS_DATA_DIR" and isinstance(value, str):
            os.environ.setdefault(name, value)
        elif name in ("JARVIS_MAC_APPS", "JARVIS_SHORTCUTS", "JARVIS_HOME_SHORTCUTS") and isinstance(value, list):
            os.environ.setdefault(name, json.dumps(value))


def main() -> None:
    try:
        selected = config_path(os.environ)
        base = read_settings(selected)
        apply_legacy_environment(base.with_environment(os.environ).data_dir)
        if os.environ.get("JARVIS_SETUP_APP") == "1" and os.environ.get("JARVIS_TAILNET_ENABLED") != "1":
            for name in ("JARVIS_TAILNET_HOST", "JARVIS_TAILNET_LOGIN", "JARVIS_TAILNET_DEVICES"):
                os.environ.pop(name, None)
        settings = base.with_environment(os.environ)
    except ConfigurationError as exc:
        raise SystemExit(f"Jarvis configuration error. {exc}") from None

    os.environ.setdefault("JARVIS_DATA_DIR", str(settings.data_dir))
    legacy_cloud = selected is None and "JARVIS_ALLOW_FREE_CLOUD" not in os.environ
    toolbox = Toolbox.configured()
    MacActions.configure(toolbox)
    try:
        memory = Memory(toolbox.store) if os.environ.get("JARVIS_MEMORY") == "1" else None
    except ImportError as exc:
        raise SystemExit("Install the memory extra first with `uv sync --locked --extra memory`.") from exc
    try:
        tailnet = Tailnet.configured()
        dashboard = DashboardSettings.configured(toolbox.store.path.parent, tailnet_enabled=tailnet is not None)
        bridge = inbox = None
        if os.environ.get("JARVIS_MUSE") == "1":
            if tailnet is not None and muse_development():
                raise ValueError("Muse development credentials require a loopback-only server.")
            bridge = configured_bridge(toolbox.store)
            path = Path(os.environ.get("JARVIS_MUSE_INBOX", str(Path.home() / "Jarvis" / "inbox")))
            inbox = Inbox(path, bridge)
    except ImportError:
        raise SystemExit("Install the Muse Bridge extra with uv sync --locked --extra bridge.") from None
    except (OSError, ValueError) as exc:
        raise SystemExit(str(exc)) from None
    if settings.briefing.daily_time or settings.briefing.weekly_time:
        if dashboard is None:
            raise SystemExit("Enable the private dashboard to schedule a briefing or weekly review.")
        if find_spec("apscheduler") is None:
            raise SystemExit("Install the scheduling extra with uv sync --locked --extra planning.")
    uvicorn.run(
        create_app(
            toolbox=toolbox,
            tailnet=tailnet,
            memory=memory,
            ollama_url=settings.ollama_url,
            cloud_enabled=settings.allow_free_cloud or legacy_cloud,
            fast_model=settings.fast_model,
            planning_model=settings.planning_model,
            code_model=settings.code_model,
            vision_model=settings.vision_model,
            dashboard=dashboard,
            bridge=bridge,
            inbox=inbox,
            briefing_settings=settings.briefing,
        ),
        host="127.0.0.1",
        port=settings.port,
        access_log=False,
        proxy_headers=False,
        ws_max_size=6_000_000 if dashboard is not None else 32_000,
        ws_ping_timeout=90,
        timeout_graceful_shutdown=15,
    )


if __name__ == "__main__":
    main()
