"""Content-addressed contracts for the offline trading core.

The hash idiom is the forecast registry's: a stable hash over the payload, so
the same id with the same payload is a no-op and the same id with a different
payload is a conflict (see ``trading.ledger``).

Nothing in this package can place, stage, size or route an order. There is no
quantity, order-type or venue field on any model, by design (plan §9.8).
"""

from __future__ import annotations

import hashlib
import json
from typing import Any, Literal

from pydantic import BaseModel, Field, model_validator

DISCLAIMER = "Research and paper only. Not advice. No orders."

#: Term weights. Trend leads, the sample gate carries most of the rest.
SCORE_WEIGHTS: dict[str, float] = {"trend": 0.5, "volatility": 0.2, "sample": 0.3}


def content_hash(payload: dict[str, Any]) -> str:
    """Stable sha256 over a canonical JSON rendering of *payload*."""
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


class ContentAddressed(BaseModel):
    """A model whose identity carries a hash of all of its own fields."""

    @property
    def content_hash(self) -> str:
        return content_hash(self.model_dump())


class ScoreTerms(BaseModel):
    """The three terms behind a pick, and their weighted total.

    ``total`` is not free: the model refuses a total that does not match the
    weighted sum, so a caller cannot hand-tune a score that the terms do not
    support.
    """

    trend: float = Field(ge=0.0, le=1.0)
    volatility: float = Field(ge=0.0, le=1.0)
    sample: float = Field(ge=0.0, le=1.0)
    total: float = Field(ge=0.0, le=1.0)

    @model_validator(mode="after")
    def _total_matches_terms(self) -> "ScoreTerms":
        expected = sum(SCORE_WEIGHTS[name] * getattr(self, name) for name in SCORE_WEIGHTS)
        if abs(self.total - expected) > 1e-6:
            raise ValueError(
                f"total {self.total} does not match the weighted terms ({expected:.6f})"
            )
        return self

    @classmethod
    def of(cls, trend: float, volatility: float, sample: float) -> "ScoreTerms":
        total = sum(
            SCORE_WEIGHTS[name] * value
            for name, value in (("trend", trend), ("volatility", volatility), ("sample", sample))
        )
        return cls(trend=trend, volatility=volatility, sample=sample, total=round(total, 6))


class SetupCandidate(ContentAddressed):
    """One strategy family at one grid point on one instrument."""

    candidate_id: str
    instrument: str
    family: str
    direction: Literal["long", "short"]
    params: dict[str, float] = Field(default_factory=dict)


class TradeSuggestion(ContentAddressed):
    """The one pick for an instrument on a run date. Research, not an order."""

    suggestion_id: str
    instrument: str
    candidate_id: str
    direction: Literal["long", "short"]
    entry: float | None = None
    stop: float | None = None
    targets: list[float] = Field(default_factory=list)
    terms: ScoreTerms
    reason: str
    disclaimer: str = DISCLAIMER

    @property
    def levels(self) -> dict[str, Any]:
        return {"entry": self.entry, "stop": self.stop, "targets": list(self.targets)}


class SuggestionOutcome(ContentAddressed):
    """What happened to a suggestion on later bars, or why it is still pending."""

    suggestion_id: str
    status: Literal["pending", "resolved", "unresolved"]
    entry_fix: float | None = None
    exit_fix: float | None = None
    ret: float | None = None
    hit: bool | None = None
    as_of: str | None = None
