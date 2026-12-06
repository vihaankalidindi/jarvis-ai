"""Schemas for user-managed personal and project memory."""

from enum import StrEnum
from typing import Annotated

from pydantic import BaseModel, ConfigDict, StringConstraints

TEXT_LIMIT = 4000
ProjectName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]
MemoryText = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=TEXT_LIMIT)
]


class MemoryKind(StrEnum):
    FACT = "fact"
    PREFERENCE = "preference"
    SUMMARY = "summary"
    PROFILE = "profile"
    GOAL = "goal"
    PROJECT = "project"
    NOTE = "note"
    DOCUMENT = "document"


class MemoryDraft(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: MemoryKind
    text: MemoryText
    project: ProjectName | None = None


class MemorySearch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    query: MemoryText
    project: ProjectName | None = None
