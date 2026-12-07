"""Run a scheduled encrypted backup for the installed Mac app."""

import json
import sys
from pathlib import Path

from scripts.backup import create


def active_data(support: Path) -> Path:
    selected = support / "active-data"
    if not selected.is_file():
        return support / "data"
    candidate = Path(selected.read_text(encoding="utf-8").strip()).resolve()
    if candidate == (support / "data").resolve() or (
        candidate.parent == (support / "restores").resolve()
        and (candidate / "jarvis.sqlite3").is_file()
    ):
        return candidate
    raise ValueError("The selected Jarvis restore is unavailable.")


def run(support: Path, source: Path | None = None) -> list[Path]:
    source = source or Path(__file__).resolve().parent.parent
    settings = json.loads((support / "backup" / "settings.json").read_text(encoding="utf-8"))
    return create(
        str(source / "bin" / "age"),
        active_data(support),
        settings["recipient"],
        [Path(value) for value in settings["destinations"]],
    )


if __name__ == "__main__":
    for output in run(Path(sys.argv[1]).resolve()):
        print(output)
