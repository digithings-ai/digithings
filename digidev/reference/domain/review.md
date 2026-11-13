<!-- EXAMPLE — one domain page. Copy to <repo>/docs/agents/review.md. -->
# Review

How a change gets read, what counts as reviewed, and what the gate enforces.

The author's reasoning is not evidence: a reviewer who watched the work being built approves the
intention, not the diff. If author and reviewer are the same agent, that is not a review. A review
covers correctness including the failure path, scope against the description, a test that fails
without the change, security, and fit.

## One finding

```
[severity] file:line — what is wrong

Why: the consequence, not the preference.
Fix: the smallest change that resolves it.
Verified: what you checked, or that you reasoned only.
```

One finding per comment: a comment holding four gets three ignored. Cite a line and propose a fix,
because a finding without one is a complaint, and never use severity for emphasis.

| Severity | Meaning | Blocks merge |
|---|---|---|
| `blocker` | breaks something, or leaks something | yes |
| `high` | wrong in a way that costs time or money | yes |
| `medium` | correct but fragile, or a trap for the next reader | no |
| `nit` | taste | no |

Every non-blocking finding still needs a disposition — `fixed <sha>`, `wont-fix`, `deferred
#<issue>`, `not-applicable` — because silence is not a disposition.

## Verdicts

`approved`, `changes requested`, or `not run`; there is no fourth. A verdict is bound to the revision
it was given on, so a new commit voids it: re-read, or record that the change is unreviewed at its
current revision. The reviewer does not rewrite the change or approve to unblock a schedule.

## The gate

`make review-gate` exits non-zero when the record is for another revision, when a `blocker` or `high`
is not `fixed <sha>`, or when a finding has no disposition. It is vendored into the repository, so a
clone runs it with nothing installed.
