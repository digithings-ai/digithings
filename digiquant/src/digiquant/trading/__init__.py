"""The offline trading core.

Candidates in, one honest suggestion out, every candidate tracked. No order can
be placed, staged or proposed from this package: no model carries a quantity,
an order type or a venue.
"""

from .contracts import (
    DISCLAIMER,
    ScoreTerms,
    SetupCandidate,
    SuggestionOutcome,
    TradeSuggestion,
    content_hash,
)

__all__ = [
    "DISCLAIMER",
    "ScoreTerms",
    "SetupCandidate",
    "SuggestionOutcome",
    "TradeSuggestion",
    "content_hash",
]
