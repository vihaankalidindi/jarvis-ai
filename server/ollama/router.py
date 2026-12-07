import re
import sys
from dataclasses import dataclass
from typing import Literal

FAST_MODEL = "qwen3:8b"
PLANNING_MODEL = "gpt-oss:20b"
VISION_MODEL = "qwen2.5vl:7b"
CODE_MODEL = "devstral:24b"
Intent = Literal["auto", "fast", "reasoning", "code", "vision"]
Profile = Literal["mac", "desktop"]

CODE = re.compile(
    r"```|\b(?:python|javascript|typescript|swiftui|sql|regex|source code|stack trace|"
    r"traceback|debug|function|compile|unit tests?)\b", re.IGNORECASE,
)
REASONING = re.compile(
    r"\b(?:plan|draft|reasoning|reason through|step by step|prove|trade-offs?|multi-step|"
    r"compare .* options|evaluate .* alternatives)\b", re.IGNORECASE,
)


@dataclass(frozen=True)
class Route:
    model: str
    notice: str = ""


def default_profile() -> Profile:
    return "mac" if sys.platform == "darwin" else "desktop"


def routes(
    prompt: str,
    intent: Intent,
    profile: Profile,
    *,
    has_image: bool,
    fast_model: str = FAST_MODEL,
    planning_model: str = PLANNING_MODEL,
    code_model: str | None = None,
    vision_model: str = VISION_MODEL,
) -> tuple[Route, ...]:
    if has_image or intent == "vision":
        return (Route(vision_model),)
    if intent == "auto":
        if CODE.search(prompt):
            intent = "code"
        elif REASONING.search(prompt):
            intent = "reasoning"
        else:
            intent = "fast"
    if intent == "code":
        model = code_model or (CODE_MODEL if profile == "mac" else "qwen2.5-coder:7b")
    elif intent == "reasoning":
        if profile == "desktop" and planning_model == PLANNING_MODEL:
            return (Route(fast_model, f"Using {fast_model} on the desktop. Complex reasoning may be weaker."),)
        model = planning_model
    else:
        return (Route(fast_model),)

    if model == fast_model:
        return (Route(model),)
    return (Route(model), Route(fast_model, f"{model} is unavailable. Using {fast_model} locally."))
