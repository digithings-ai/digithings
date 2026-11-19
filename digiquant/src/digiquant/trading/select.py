"""Select: exactly one suggestion, or an explicit "no setup", per instrument.

The reason line is built from the score terms, so a reader can see why this
candidate and not another. The disclaimer travels with the suggestion.
"""

from __future__ import annotations

from typing import Iterable, Mapping, Sequence

from pydantic import BaseModel

from .contracts import DISCLAIMER, ScoreTerms, SetupCandidate, TradeSuggestion
from .evaluate import Evaluation

DEFAULT_RUN_TERMS = {"trend": 0.5, "volatility": 0.2, "sample": 0.3}


def _clamp01(value: float) -> float:
    return max(0.0, min(1.0, value))


def terms_for(evaluation: Evaluation) -> ScoreTerms:
    """Terms read off the IN-SAMPLE side: trend, drawdown as volatility, sample size.

    Deliberately not the held-out side. Selecting the best of N candidates on the
    holdout turns that holdout into the selection set and makes the "held-out"
    figure optimistically biased. The in-sample half chooses; the held-out half
    is reported untouched in the Evaluation.
    """
    side = evaluation.in_sample
    if evaluation.refused or side.num_trades == 0:
        return ScoreTerms.of(0.0, 0.0, 0.0)
    trend = _clamp01((side.sharpe_ratio or 0.0) / 2.0)
    volatility = _clamp01(abs(side.max_drawdown_pct or 0.0) / 10.0)
    sample = _clamp01(side.num_trades / 100.0)
    return ScoreTerms.of(trend, volatility, sample)


def score_candidate(evaluation: Evaluation, terms: ScoreTerms | None = None) -> float:
    if evaluation.refused:
        return 0.0
    chosen = terms if terms is not None else terms_for(evaluation)
    return chosen.total


class Selection(BaseModel):
    instrument: str
    suggestion: TradeSuggestion | None = None
    reason: str
    disclaimer: str = DISCLAIMER


def _levels(candidate: SetupCandidate) -> tuple[float | None, float | None, list[float]]:
    params = candidate.params
    entry = params.get("entry")
    stop = params.get("stop")
    target = params.get("target")
    targets = [float(target)] if target is not None else []
    return (
        float(entry) if entry is not None else None,
        float(stop) if stop is not None else None,
        targets,
    )


def _figure(value: float | None, unit: str = "") -> str:
    """A figure, or the truth about its absence. Never a zero standing in for missing."""
    return "not reported" if value is None else f"{value:.2f}{unit}"


def _reason(terms: ScoreTerms, evaluation: Evaluation) -> str:
    """Why this candidate, and what the half it did not compete on actually did.

    The holdout never picks the winner — that would turn it into the selection set
    — so its numbers are carried here as evidence instead, where a reader can see
    whether the choice generalised.
    """
    held = evaluation.held_out
    return (
        f"chosen on terms: trend {terms.trend:.2f}, volatility {terms.volatility:.2f}, "
        f"sample {terms.sample:.2f} (total {terms.total:.2f}); "
        f"held-out (not used to choose): {held.num_trades} trades, "
        f"{_figure(held.total_return_pct, '%')} return, "
        f"{_figure(held.sharpe_ratio)} sharpe, "
        f"{_figure(held.max_drawdown_pct, '%')} drawdown"
    )


def select(
    candidates: Iterable[SetupCandidate],
    evaluations: Mapping[str, Evaluation],
    *,
    run_date: str,
    terms: Mapping[str, ScoreTerms] | None = None,
) -> Sequence[Selection]:
    by_instrument: dict[str, list[SetupCandidate]] = {}
    for candidate in candidates:
        by_instrument.setdefault(candidate.instrument, []).append(candidate)

    selections: list[Selection] = []
    for instrument in sorted(by_instrument):
        pool = by_instrument[instrument]
        scored: list[tuple[float, SetupCandidate, ScoreTerms]] = []
        refused = 0
        first_refusal: str | None = None
        for candidate in pool:
            evaluation = evaluations[candidate.candidate_id]
            if evaluation.refused:
                refused += 1
                if first_refusal is None:
                    first_refusal = evaluation.refused_reason
                continue
            candidate_terms = (
                terms[candidate.candidate_id]
                if terms and candidate.candidate_id in terms
                else terms_for(evaluation)
            )
            scored.append(
                (score_candidate(evaluation, candidate_terms), candidate, candidate_terms)
            )

        if not scored:
            selections.append(
                Selection(
                    instrument=instrument,
                    reason=f"no setup: {len(pool)} candidates, {refused} refused "
                    f"({first_refusal or 'no reason recorded'})",
                )
            )
            continue

        scored.sort(key=lambda row: (-row[0], row[1].candidate_id))
        total, winner, winner_terms = scored[0]
        entry, stop, targets = _levels(winner)
        selections.append(
            Selection(
                instrument=instrument,
                suggestion=TradeSuggestion(
                    suggestion_id=f"{instrument}-{run_date}",
                    instrument=instrument,
                    candidate_id=winner.candidate_id,
                    direction=winner.direction,
                    entry=entry,
                    stop=stop,
                    targets=targets,
                    terms=winner_terms,
                    reason=_reason(winner_terms, evaluations[winner.candidate_id]),
                ),
                reason=_reason(winner_terms, evaluations[winner.candidate_id])
                if len(scored) == 1
                else f"{_reason(winner_terms, evaluations[winner.candidate_id])}; best of {len(scored)}",
            )
        )

    return selections
