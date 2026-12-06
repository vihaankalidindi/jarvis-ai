"""Display metadata for local and imported records."""

from datetime import datetime, timezone
from typing import Any, Literal

from pydantic import AwareDatetime, Field

from .schemas import Contract


class Source(Contract):
    name: str
    app: str | None = None
    observed_at: AwareDatetime
    fetched_at: AwareDatetime
    freshness: Literal["local", "fresh", "aging", "stale"] = "local"
    age_seconds: int = Field(ge=0)
    url: str | None = None
    conflict: bool = False

    @classmethod
    def local(cls, timestamp: float, now: datetime) -> "Source":
        at = datetime.fromtimestamp(timestamp, timezone.utc)
        return cls(
            name="Jarvis",
            observed_at=at,
            fetched_at=at,
            age_seconds=max(0, int(now.timestamp() - timestamp)),
        )

    @classmethod
    def imported(cls, record: dict[str, Any]) -> "Source":
        provenance = record["provenance"]
        return cls(
            name=record["source_id"],
            app=provenance["app"],
            observed_at=record["observed_at"],
            fetched_at=record["fetched_at"],
            age_seconds=record["age_seconds"],
            freshness=record["freshness"],
            url=provenance.get("url") or record["payload"].get("url"),
            conflict=record["conflict"],
        )

    @property
    def current(self) -> bool:
        return self.freshness != "stale" and not self.conflict
