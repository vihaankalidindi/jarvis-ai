import re
import sys
from dataclasses import dataclass
from typing import Literal

FAST_MODEL = "qwen3:8b"
VISION_MODEL = "qwen2.5vl:7b"
Intent = Literal["auto", "fast", "reasoning", "code", "vision"]
Profile = Literal["mac", "desktop"]

CODE = re.compile(
    r"```|\b(?:python|javascript|typescript|swiftui|sql|regex|source code|stack trace|"
    r"traceback|debug|function|compile|unit tests?)\b", re.IGNORECASE,
)
REASONING = re.compile(
    r"\b(?:plan|reasoning|reason through|step by step|prove|trade-offs?|multi-step|"
    r"compare .* options|evaluate .* alternatives)\b", re.IGNORECASE,
)


@dataclass(frozen=True)
class Route:
    model: str
    notice: str = ""


def default_profile() -> Profile:
    return "mac" if sys.platform == "darwin" else "desktop"


def routes(prompt: str, intent: Intent, profile: Profile, *, has_image: bool) -> tuple[Route, ...]:
    if has_image or intent == "vision":
        return (Route(VISION_MODEL),)
    if intent == "auto":
        if CODE.search(prompt):
            intent = "code"
        elif REASONING.search(prompt):
            intent = "reasoning"
        else:
            intent = "fast"
    if intent == "code":
        model = "devstral:24b" if profile == "mac" else "qwen2.5-coder:7b"
    elif intent == "reasoning" and profile == "mac":
        model = "gpt-oss:20b"
    elif intent == "reasoning":
        return (Route(FAST_MODEL, "Using the desktop's 8B model. Complex reasoning may be weaker."),)
    else:
        return (Route(FAST_MODEL),)

    return (Route(model), Route(FAST_MODEL, f"{model} is unavailable. Using the local 8B model."))
