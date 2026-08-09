"""Typed read result with live/cache provenance for API envelopes."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Generic, Literal, TypeVar

from app.schemas import ResponseMeta, SuccessEnvelope

T = TypeVar("T")

DataSource = Literal["live", "cache", "memory"]


@dataclass(frozen=True)
class DataRead(Generic[T]):
    data: T
    source: DataSource = "live"
    cached_at: datetime | None = None
    message: str | None = None

    def meta(self) -> ResponseMeta:
        stale = self.source == "cache"
        default_message = None
        if stale:
            default_message = (
                self.message
                or "Atlas unreachable — serving last successful snapshot from API disk cache."
            )
        return ResponseMeta(
            source=self.source,
            stale=stale,
            cachedAt=self.cached_at,
            message=default_message,
        )

    def envelope(self) -> SuccessEnvelope[T]:
        return SuccessEnvelope(data=self.data, meta=self.meta())
