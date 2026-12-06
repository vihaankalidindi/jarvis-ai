"""Owner-controlled freshness, conflict, and pull settings."""

import json
from pathlib import Path
from typing import Annotated, Literal

from pydantic import Field, StrictBool, ValidationError, model_validator

from .schemas import Contract, Identifier, Label, RecordFilter, SourceKind, SPECS

DEFAULT_ORDER: tuple[SourceKind, ...] = ("manual", "muse", "file", "jarvis-pull")
FINANCIAL_ORDER: tuple[SourceKind, ...] = ("file", "manual", "muse", "jarvis-pull")


class TypePolicy(Contract):
    ttl_seconds: Annotated[int, Field(strict=True, ge=1, le=365 * 86400)] | None = None
    aging_fraction: Annotated[float, Field(gt=0, lt=1)] = 0.8
    grace_seconds: Annotated[int, Field(strict=True, ge=0, le=86400)] = 1800
    allow_direct: StrictBool = False
    source_priority: Annotated[tuple[SourceKind, ...], Field(min_length=1, max_length=4)] | None = (
        None
    )
    prefer_fresh: StrictBool | None = None
    conflict_fraction: Annotated[float, Field(ge=0, le=1)] = 0.05


class WantedRule(Contract):
    type: Identifier
    filters: RecordFilter = Field(default_factory=RecordFilter)
    reason: Label
    priority: Annotated[int, Field(strict=True, ge=0, le=100)] = 50


class BridgePolicy(Contract):
    records: dict[str, TypePolicy] = Field(default_factory=dict)
    wants: Annotated[list[WantedRule], Field(max_length=50)] = Field(default_factory=list)
    anomaly_window_seconds: Annotated[int, Field(ge=60, le=3600)] = 300
    max_window_records: Annotated[int, Field(ge=20, le=2000)] = 180
    max_window_invalid: Annotated[int, Field(ge=2, le=50)] = 5

    @model_validator(mode="after")
    def known_types(self) -> "BridgePolicy":
        if set(self.records) - SPECS.keys() or any(rule.type not in SPECS for rule in self.wants):
            raise ValueError("The bridge policy contains an unknown record type.")
        return self

    def rule(self, record_type: str) -> TypePolicy:
        return self.records.get(record_type, TypePolicy())

    def ttl(self, record_type: str) -> int:
        return self.rule(record_type).ttl_seconds or SPECS[record_type].ttl

    def priority(self, record_type: str) -> tuple[SourceKind, ...]:
        return self.rule(record_type).source_priority or (
            FINANCIAL_ORDER if SPECS[record_type].financial else DEFAULT_ORDER
        )

    @classmethod
    def load(cls, path: Path) -> "BridgePolicy":
        if not path.exists():
            return cls()
        from .privacy import check_sensitive

        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            check_sensitive(raw)
            return cls.model_validate(raw)
        except (ValidationError, ValueError, RecursionError):
            raise ValueError(
                "Check the Muse policy file for valid rules and safe filters."
            ) from None


Status = Literal["fresh", "aging", "stale"]
