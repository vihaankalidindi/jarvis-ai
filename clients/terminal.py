import argparse
import base64
import json
import sys
from collections.abc import Iterator
from pathlib import Path

import httpx

from server.local_ports import local_port

JARVIS_URL = f"http://127.0.0.1:{local_port('JARVIS_PORT', 8765)}"


class ChatError(RuntimeError):
    """The Jarvis server could not complete the answer."""


def answer_fragments(
    client: httpx.Client, prompt: str, *, intent: str = "auto", allow_free_cloud: bool = False,
    image: str | None = None, project: str | None = None,
) -> Iterator[str]:
    payload = {"prompt": prompt}
    if intent != "auto":
        payload["intent"] = intent
    if allow_free_cloud:
        payload["allow_free_cloud"] = True
    if image is not None:
        payload["image"] = image
    if project is not None:
        payload["project"] = project
    with client.stream("POST", "/v1/chat", json=payload) as response:
        if response.status_code == 422:
            raise ChatError("Enter a prompt of 1 to 8,000 characters.")
        response.raise_for_status()

        for line in response.iter_lines():
            if not line.strip():
                continue
            match json.loads(line):
                case {"type": "delta", "text": str(fragment)}:
                    yield fragment
                case {"type": "notice", "message": str(message)}:
                    print(message, file=sys.stderr, flush=True)
                case {"type": "approval", "id": str(approval), "summary": str(summary)}:
                    print(f"Approval required. {summary}.\nRun with --approve {approval} or --deny {approval}.",
                          file=sys.stderr, flush=True)
                case {"type": "done"}:
                    return
                case {"type": "error", "message": str(message)}:
                    raise ChatError(message)
                case _:
                    raise ChatError("Jarvis returned an invalid chat event.")

    raise ChatError("Jarvis closed the stream before completing the answer.")


def main() -> int:
    parser = argparse.ArgumentParser(description="Ask your local Jarvis server a question.")
    parser.add_argument("prompt", nargs="?", help="Question to ask. Omit to enter it in the terminal.")
    commands = parser.add_mutually_exclusive_group()
    commands.add_argument("--approve", metavar="ID")
    commands.add_argument("--deny", metavar="ID")
    commands.add_argument("--audit", action="store_true", help="Show recent local tool activity.")
    commands.add_argument("--alarms", action="store_true", help="Show scheduled timers and reminders.")
    parser.add_argument("--audit-before", type=int, metavar="ID", help="Show audit entries older than this ID.")
    parser.add_argument("--project", metavar="NAME", help="Use saved memory from this project.")
    parser.add_argument("--intent", choices=("auto", "fast", "reasoning", "code", "vision"), default="auto")
    parser.add_argument("--image", type=Path, metavar="JPEG_OR_PNG", help="Attach a photo for the local vision model.")
    parser.add_argument(
        "--allow-free-cloud", action="store_true",
        help="Approve sending this prompt to Google only if local generation fails and billing is disabled.",
    )
    args = parser.parse_args()
    if args.audit_before is not None and (not args.audit or args.audit_before < 1):
        parser.error("--audit-before requires --audit and a positive record ID.")

    printed_text = False
    try:
        with httpx.Client(
            base_url=JARVIS_URL,
            timeout=httpx.Timeout(310.0, connect=5.0),
            trust_env=False,
        ) as client:
            if approval := args.approve or args.deny:
                response = client.post(f"/v1/approvals/{approval}", json={"approved": args.approve is not None})
                if not response.is_success:
                    raise ChatError(response.json().get("detail", "Approval failed."))
                print(response.json()["result"])
                return 0
            if args.audit or args.alarms:
                params = {"before": args.audit_before} if args.audit_before is not None else None
                response = client.get("/v1/audit" if args.audit else "/v1/alarms", params=params)
                response.raise_for_status()
                print(json.dumps(response.json(), indent=2))
                return 0
            prompt = args.prompt
            if prompt is None:
                prompt = input("You> " if sys.stdin.isatty() else "")
            image = None
            if args.image is not None:
                with args.image.open("rb") as file:
                    photo = file.read(4_200_001)
                if len(photo) > 4_200_000 or not photo.startswith((b"\xff\xd8\xff", b"\x89PNG\r\n\x1a\n")):
                    raise ChatError("Use a JPEG or PNG file no larger than 4.2 MB.")
                image = base64.b64encode(photo).decode("ascii")
            for fragment in answer_fragments(
                client, prompt, intent=args.intent, allow_free_cloud=args.allow_free_cloud, image=image,
                project=args.project,
            ):
                print(fragment, end="", flush=True)
                printed_text = True
        print()
        return 0
    except KeyboardInterrupt:
        print(file=sys.stderr)
        return 130
    except EOFError:
        error = "Enter a prompt to ask Jarvis."
    except (httpx.ConnectError, httpx.ConnectTimeout):
        error = "Could not reach Jarvis. Start it with `python -m server`."
    except (httpx.RequestError, httpx.HTTPStatusError):
        error = "The connection to Jarvis failed. Check the server terminal."
    except json.JSONDecodeError:
        error = "Jarvis returned an invalid chat event."
    except ChatError as exc:
        error = str(exc)
    except OSError as exc:
        error = f"Could not read the attachment. {exc}"

    if printed_text:
        print()
    print(error, file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
