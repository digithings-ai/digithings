# Agent Guide: digibot

## Purpose

digibot is the heartbeat, audit, and gateway layer of digithings. Today it ships three
implemented concerns: a single-shot **heartbeat runner** that pings digigraph and digiquant
health endpoints and logs results, an **append-only JSONL audit log** consumed by every
service in the stack, and an **agent scheduler** (cron + continuous + lifecycle) with
durable state. The OpenClaw gateway (Slack/Discord/Telegram adapters, session manager,
WebSocket control plane) is deferred to a future phase.

---

## Read First

In this order, before writing any code:

1. [`ARCHITECTURE.md`](ARCHITECTURE.md) — full implementation state, heartbeat behaviour, audit log behaviour, security analysis, what is NOT implemented today
2. [`../AGENTS.md`](../AGENTS.md) — non-negotiable stack-wide rules
3. [`../ROADMAP.md`](../ROADMAP.md) — OpenClaw gateway and channel adapters are deferred; do not implement them
4. `../docs/agent-backlog/INDEX.md` — current task queue

---

## Pre-Flight Checklist

Before making any change to `digibot/`:

- [ ] Read `ARCHITECTURE.md` Section 2 (Implementation State) and Section 3 (API Surface)
- [ ] Run `pytest ../tests/dc -m unit -v` from `digibot/` (or `pytest tests/dc -m unit -v` from the repo root) — 37 tests, passes before and after
- [ ] Run `ruff check digibot/ && ruff format --check digibot/` — zero errors
- [ ] Confirm `audit_log()` redaction is not weakened — keys containing `password`, `api_key`, `token`, `secret` must be `[REDACTED]`
- [ ] Confirm `AUDIT_SINK_URL` POST failure is silently swallowed (fire-and-forget) — do not let it crash the heartbeat
- [ ] Confirm no new HTTP server is added to digibot without explicit Phase 2 scope
- [ ] Confirm the drift check logs `drift_check_skipped` when no digikey API key is set
      (`DIGIBOT_DIGIKEY_API_KEY` / `DIGIKEY_API_KEY`) — the API key is the gate, not
      `DIGIKEY_URL`, which defaults to `http://127.0.0.1:8005`

---

## Non-Negotiable Rules

Beyond root `AGENTS.md`:

- **Audit log is append-only**: `audit_log()` must never delete, overwrite, or truncate existing entries. Parent directory creation is safe; rotation is not implemented and must not be added without explicit scope.
- **Redaction is not optional**: The four key patterns (`password`, `api_key`, `token`, `secret`) must always be redacted before writing. Never bypass redaction in a "fast path."
- **ADDM is auth-gated**: `/check_drift` requires a digikey bearer from `digikey_bearer_token()`. Without it the heartbeat logs `drift_check_skipped` — not a logic stub. Drift can fire when Sharpe history exists (≥3 observations).
- **No HTTP server without scope**: digibot has no REST API of its own. Do not add one without a Phase 2 task that covers auth, loopback binding, and scope enforcement.
- **Heartbeat is single-shot**: `python -m digibot` / `digibot heartbeat` runs one cycle
  and exits. The Docker loop (`while true; do python -m digibot; sleep 1800; done`) is
  external. Do not add a daemon loop inside the heartbeat runner.
- **Scheduler is separate from heartbeat**: `digibot schedule …` owns agent lifecycle
  (start/stop/pause/resume) and next-run persistence. Continuous mode is expressed as
  `interval_seconds` between isolated ticks — supervisors invoke `Scheduler.tick()` with an
  explicit `runner=`, or call `digibot schedule tick`. The bare CLI `schedule tick` builds
  its `Scheduler` with `runner=_dispatch_agent` (`cli.py:105`), which routes
  `web-watch-tick` to `monitors_tick.run_due_monitors()` — it fails on a missing
  `DIGIBOT_DIGIKEY_API_KEY`, not on a missing runner — and sends every other agent name to
  `default_agent_runner`, which raises `AgentRunnerNotConfiguredError`: due agents are
  recorded `error` and the command exits non-zero rather than reporting `ok`.
  Do not merge the scheduler daemon into `heartbeat_runner`.
- **AUDIT_SINK_URL is best-effort**: Any exception from the remote POST must be caught and swallowed. Never let audit sink failures propagate to the caller.
- **No channel adapters**: Do not add Slack, Discord, Telegram, or WhatsApp integration. That is OpenClaw scope, Phase 2+.

---

## Test Commands

```bash
# Unit tests (no stack required). Run from digibot/ — ../tests/dc is this
# pyproject's testpaths; from the repo root the same suite is tests/dc.
pytest ../tests/dc -m unit -v

# Scheduler / cron tests
pytest ../tests/dc/test_scheduler.py -v

# Single test file
pytest ../tests/dc/test_audit.py -v

# Full unit suite
make test-unit

# Lint
ruff check digibot/ && ruff format --check digibot/

# Manual heartbeat run (requires stack up)
make up
python -m digibot
# or: digibot heartbeat

# Schedule status (loads digibot/src/digibot/data/agents/*.yaml)
digibot schedule status

# Inspect audit log
cat digiquant/results/audit/events.jsonl | head -20
```

---


---

## More

Extension patterns, anti-patterns, and integration boundaries live in [`ARCHITECTURE.md`](ARCHITECTURE.md). Update that doc when changing interfaces or behavior.
