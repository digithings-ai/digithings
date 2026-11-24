"""A self-review must stay detectable under the trailer's current name.

The reviewer/author identity is read from a trailer the writing seat leaves in
the PR body or a commit message. That vocabulary was renamed when the old
product name was retired from this repository, and the rename is only safe if
both spellings are still recognised: the harness writers outside this repo kept
emitting the legacy ones, and a trailer that stops being parsed turns a seat's
own review into a counted review pass — the failure REF-4631 exists to prevent.
"""

import importlib.util
from pathlib import Path

import pytest

pytestmark = pytest.mark.unit

REPO = Path(__file__).resolve().parents[2]
MODULE = REPO / "scripts" / "review_pass_filter.py"


def load_filter():
    spec = importlib.util.spec_from_file_location("review_pass_filter", MODULE)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def review():
    return load_filter()


@pytest.mark.parametrize(
    "trailer,kind,value",
    [
        # current, neutral spelling
        ("Seat-Agent-Id: alpha-1", "seat", "alpha-1"),
        ("Seat-Agent: alpha-1", "seat", "alpha-1"),
        ("Seat: alpha-1", "seat", "alpha-1"),
        ("Run-Id: run-7", "run", "run-7"),
        ("Session-Id: sess-9", "session", "sess-9"),
        # legacy spelling the external writers still emit
        ("Paperclip-Agent-Id: alpha-1", "seat", "alpha-1"),
        ("Paperclip-Agent: alpha-1", "seat", "alpha-1"),
        ("Paperclip-Seat: alpha-1", "seat", "alpha-1"),
        ("Paperclip-Run-Id: run-7", "run", "run-7"),
    ],
)
def test_every_trailer_spelling_is_read_as_an_identity(review, trailer, kind, value):
    assert review.identity_from_text(trailer) == {kind: frozenset({value})}


def test_both_spellings_of_the_same_trailer_agree(review):
    legacy = review.identity_from_text("Paperclip-Agent-Id: alpha-1")
    current = review.identity_from_text("Seat-Agent-Id: alpha-1")
    assert legacy == current


def test_a_self_review_is_refused_under_either_spelling(review):
    """The REF-4631 shape: the authoring seat reviews its own PR."""
    for trailer in ("Seat-Agent-Id: alpha-1", "Paperclip-Agent-Id: alpha-1"):
        author = review.identity_from_text(trailer)
        reviewer = review.identity_from_text(trailer)
        assert review.independence_reason(author, reviewer) is not None


def test_a_different_seat_still_passes(review):
    author = review.identity_from_text("Seat-Agent-Id: alpha-1")
    reviewer = review.identity_from_text("Seat-Agent-Id: beta-2")
    assert review.independence_reason(author, reviewer) is None


def test_the_dt_seat_marker_is_unchanged(review):
    text = "<!-- dt-seat agent=alpha-1 run=run-7 -->"
    assert review.identity_from_text(text) == {
        "seat": frozenset({"alpha-1"}),
        "run": frozenset({"run-7"}),
    }


def test_prose_that_only_mentions_a_seat_is_not_an_identity(review):
    text = "I asked the seat to look at this, not Seat-Agent-Id: alpha-1 in a sentence."
    assert review.identity_from_text(text) == {}


def test_a_placeholder_value_names_nobody(review):
    assert review.identity_from_text("Seat-Agent-Id: none") == {}
