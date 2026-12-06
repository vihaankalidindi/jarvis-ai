import argparse
import json
import sys
from pathlib import Path

import httpx

from core.memory import TEXT_LIMIT, MemoryKind

from .terminal import JARVIS_URL


def main() -> int:
    parser = argparse.ArgumentParser(description="Inspect and edit local Jarvis memory.")
    actions = parser.add_subparsers(dest="action", required=True)
    listing = actions.add_parser("list")
    listing.add_argument("--project")
    listing.add_argument("--before", type=int, help="List entries older than this record ID.")
    actions.add_parser("summarize", help="Summarize recent history locally and save the summary.")
    search = actions.add_parser("search")
    search.add_argument("query")
    search.add_argument("--project")
    for name in ("add", "edit"):
        form = actions.add_parser(name)
        if name == "edit":
            form.add_argument("id", type=int)
        form.add_argument("kind", choices=[kind.value for kind in MemoryKind])
        form.add_argument("text", nargs="?")
        form.add_argument("--file", type=Path, help="Read UTF-8 text from a local file.")
        form.add_argument("--project")
    actions.add_parser("delete").add_argument("id", type=int)
    args = parser.parse_args()
    draft = None
    if args.action in ("add", "edit"):
        if (args.text is None) == (args.file is None):
            parser.error("Provide text or one --file.")
        text = args.text
        if args.file is not None:
            try:
                with args.file.open(encoding="utf-8") as source:
                    text = source.read(TEXT_LIMIT + 1)
            except (OSError, UnicodeError):
                parser.error("Could not read that UTF-8 file.")
        if len(text) > TEXT_LIMIT:
            parser.error(f"Memory records can have up to {TEXT_LIMIT} characters.")
        draft = {"kind": args.kind, "text": text, "project": args.project}
    try:
        with httpx.Client(base_url=JARVIS_URL, trust_env=False, timeout=60) as client:
            if args.action == "list":
                params = {
                    key: value for key, value in {"project": args.project, "before": args.before}.items()
                    if value is not None
                }
                response = client.get("/v1/memory", params=params)
            elif args.action == "summarize":
                response = client.post("/v1/memory/summarize", json={"approved": True})
            elif args.action == "search":
                response = client.post("/v1/memory/search", json={"query": args.query, "project": args.project})
            elif args.action == "add":
                response = client.post("/v1/memory", json=draft)
            else:
                response = client.post(f"/v1/memory/{args.id}/change", json={"replacement": draft})
            data = response.json()
            if not response.is_success:
                detail = data.get("detail")
                print(detail if isinstance(detail, str) else "Check the memory kind, text, project, and record ID.",
                      file=sys.stderr)
                return 1
            if args.action in ("edit", "delete"):
                print(data["summary"])
                print(f"Approve with python -m clients.terminal --approve {data['id']}")
                print(f"Decline with python -m clients.terminal --deny {data['id']}")
            else:
                print(json.dumps(data, ensure_ascii=False, indent=2))
        return 0
    except (httpx.HTTPError, ValueError) as exc:
        print(f"Memory request failed. {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
