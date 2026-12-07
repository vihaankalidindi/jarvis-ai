"""Reject TypeScript module names that resolve ambiguously on macOS."""

from collections import defaultdict
from pathlib import Path


def main() -> None:
    root = Path(__file__).resolve().parent.parent / "web" / "src"
    stems: dict[str, list[str]] = defaultdict(list)
    for source in root.rglob("*"):
        if source.suffix in {".ts", ".tsx", ".js", ".jsx"}:
            relative = source.relative_to(root)
            key = str(relative.parent / relative.stem).casefold()
            stems[key].append(str(relative))
    duplicates = [names for names in stems.values() if len(names) > 1]
    if duplicates:
        pairs = "; ".join(", ".join(sorted(names)) for names in duplicates)
        raise SystemExit(f"Ambiguous web modules on case-insensitive macOS: {pairs}")
    print("Web module names are unambiguous on macOS.")


if __name__ == "__main__":
    main()
