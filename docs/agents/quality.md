# Quality

What "done" means here, and which shortcuts are not allowed.

The quality bar is **review, not a self-score**: `/review`, an in-session review or `review-and-ship`,
with the hatches in [`CODE_REVIEW_POLICY.md`](CODE_REVIEW_POLICY.md). They cover security, quality,
optimisation and accuracy. Do not route through the CodeRabbit Cursor plugin. Prefer Cursor Bugbot
when it is available; do not re-run a paid bot on the same commit after trivial push-ups.

**Every review run produces a review record.** Whatever the venue, post the findings on the record
(a PR comment carrying `<!-- in-session-review -->`) and file the durable copy as an issue-tracker ticket
attachment or in a private repo — never a committed file here: no `docs/reviews/pr/`, no `review-*.md`
anywhere, no review, report, handoff or plan at the root. Plans go in `docs/plans/`, research in
`docs/research/`, throwaway scratch in `.agent-tmp/`. The record carries the reviewer, the subject, the
verdict, severity counts and file:line evidence. A review that exists only in chat is not coverage.

**Presentation-only frontend** (`packages/design/**`, `**.css`, static marketing pages): iterate on
one branch off `develop` with a live preview (`.claude/launch.json` dev servers), and open one PR
when the look is approved. Gates that still apply: gitleaks, app builds, the digithings deploy
build-check (#1310).

## Human gate

Always a human decision, and these also block an agent merge — stop and ask:

- Auth, JWT or crypto (`digikey/`)
- Broker adapters and live-trading paths (`digiquant/src/digiquant/brokers/`)
- A new external service dependency, or a change to network exposure

Everything else merges on green CI plus review coverage; the `risk:*` gating was retired in 2026-09.
Never gate on Cursor's Low/Medium/High label either — it measures blast radius, and a Low-rated two-file
diff shipped two false public claims. Gate on paths, and on whether a public factual claim changed.

## Stack rules

- Polars only — never pandas.
- Pydantic v2 everywhere, strict typing, ruff-clean at line length 100.
- LangGraph supervisor and sub-graph orchestration; LiteLLM with caching. NautilusTrader for every
  backtest, optimise and live path. MCP-first: every capability is a discoverable tool.
- **Pointer cursors are kit-level**: interactive parts of `@digithings/ui` set `cursor-pointer` and
  `cursor-not-allowed` when disabled. App-local `cursor-*` utilities are refused by the canon guard
  (`apps/digiweb` excepted) — a missing cursor means a missing kit part.
- Tools whose output gates CI (`ruff`, `mypy`, `pytest`, `pytest-cov`, `mcp`) stay bounded to their
  current major; runtime libraries stay unbounded, because a library's cap propagates to consumers.
  Raise a bound in its own PR with the resulting fixes.

## Before modifying a component

1. Read `{component}/AGENTS.md` — pre-flight checklist and anti-patterns.
2. Read `{component}/ARCHITECTURE.md` — module map, API, data models, extension guide.
3. Update `{component}/ARCHITECTURE.md` after any interface or behaviour change.
