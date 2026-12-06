"""Permission tiers and the results returned by the local tool registry."""

from enum import StrEnum
from typing import NotRequired, TypedDict


class Permission(StrEnum):
    READ = "READ"
    DRAFT = "DRAFT"
    ACT = "ACT"


class ToolResult(TypedDict):
    text: NotRequired[str]
    id: NotRequired[str]
    summary: NotRequired[str]
