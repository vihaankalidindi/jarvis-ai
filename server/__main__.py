import json
import os
from pathlib import Path

import uvicorn

from .api import create_app
from .access import Tailnet
from .local_ports import local_port
from .mac_actions import MacActions
from .memory import Memory
from .tools import Toolbox


def main() -> None:
    settings = Path(os.environ.get("JARVIS_DATA_DIR", "data")).expanduser() / "config.json"
    if settings.is_file():
        for name, value in json.loads(settings.read_text(encoding="utf-8")).items():
            if name.startswith("JARVIS_") and name != "JARVIS_DATA_DIR" and isinstance(value, str):
                os.environ.setdefault(name, value)
            elif name in ("JARVIS_MAC_APPS", "JARVIS_SHORTCUTS", "JARVIS_HOME_SHORTCUTS") and isinstance(value, list):
                os.environ.setdefault(name, json.dumps(value))
    toolbox = Toolbox.configured()
    MacActions.configure(toolbox)
    memory = Memory(toolbox.store) if os.environ.get("JARVIS_MEMORY") == "1" else None
    uvicorn.run(
        create_app(toolbox=toolbox, tailnet=Tailnet.configured(), memory=memory),
        host="127.0.0.1",
        port=local_port("JARVIS_PORT", 8765),
        access_log=False,
        proxy_headers=False,
        ws_max_size=32_000,
        ws_ping_timeout=90,
        timeout_graceful_shutdown=15,
    )


if __name__ == "__main__":
    main()
