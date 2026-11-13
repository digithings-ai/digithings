<!-- EXAMPLE — the change description. Copy to <repo>/.github/PULL_REQUEST_TEMPLATE.md. -->
## Fit

<!-- Which stated priority does this serve? Cite it. Or: Conflict: <non-goal> — not built. -->

## What changed

<!-- One or two sentences: what a reviewer needs that the diff does not already say. -->

## How it was verified

<!-- The exact command and its result. If the check could not run, say why and what you ran instead. -->

## Findings

<!-- Every finding gets a disposition before merge. blocker and high must be "fixed <sha>". -->

| # | Severity | Disposition |
|---|---|---|
|  |  |  |

## Checklist

- [ ] A test fails without this change and passes with it
- [ ] The full suite passes locally, not only the tests that were touched
- [ ] No new dependency without approval
- [ ] No secret, token or machine-specific path in the diff
- [ ] Generated files were regenerated, not hand-edited, and `make review-gate` passes
