import argparse
import json
import sys

import httpx

from .terminal import JARVIS_URL

KINDS = ("fact", "preference", "summary")


def main() -> int:
    parser = argparse.ArgumentParser(description="Inspect and edit local Jarvis memory.")
    actions = parser.add_subparsers(dest="action", required=True)
    actions.add_parser("list")
    actions.add_parser("summarize", help="Summarize recent history locally and save the summary.")
    search = actions.add_parser("search")
    search.add_argument("query")
    for name in ("add", "edit"):
        form = actions.add_parser(name)
        if name == "edit":
            form.add_argument("id", type=int)
        form.add_argument("kind", choices=KINDS)
        form.add_argument("text")
    actions.add_parser("delete").add_argument("id", type=int)
    args = parser.parse_args()
    try:
        with httpx.Client(base_url=JARVIS_URL, trust_env=False, timeout=60) as client:
            if args.action == "list":
                response = client.get("/v1/memory")
            elif args.action == "summarize":
                response = client.post("/v1/memory/summarize", json={"approved": True})
            elif args.action == "search":
                response = client.post("/v1/memory/search", json={"query": args.query})
            elif args.action == "add":
                response = client.post("/v1/memory", json={"kind": args.kind, "text": args.text})
            else:
                replacement = {"kind": args.kind, "text": args.text} if args.action == "edit" else None
                response = client.post(f"/v1/memory/{args.id}/change", json={"replacement": replacement})
            data = response.json()
            if not response.is_success:
                print(data.get("detail", "The memory request failed."), file=sys.stderr)
                return 1
            if args.action in ("edit", "delete"):
                print(data["summary"])
                print(f"Confirm with clients.terminal --approve {data['id']} or decline with --deny.")
            else:
                print(json.dumps(data, ensure_ascii=False, indent=2))
        return 0
    except (httpx.HTTPError, ValueError) as exc:
        print(f"Memory request failed. {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
