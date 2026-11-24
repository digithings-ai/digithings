# digibot Architecture

**Component:** digibot — Gateway, Heartbeat, and Audit Layer
**Status:** Phase 3 (heartbeat + audit implemented); OpenClaw gateway deferred
**Last updated:** 2026-09-15

---

## 1. Overview

digibot is the intended user-facing gateway and runtime layer for the digithings stack. Its full vision encompasses a persistent, multi-channel interface (Slack, Discord, Telegram, WhatsApp), session and queue management, a WebSocket control plane, and a self-healing loop driven by ADDM drift detection. In practice, as of Phase 3, three concerns are implemented:

1. **Heartbeat runner** — a single-shot Python script that pings digigraph and digiquant health endpoints, checks strategy drift via digiquant `GET /check_drift` (requires a digikey bearer), and logs results to the JSONL audit file.
2. **JSONL audit log** — an append-only structured log; digibot callers use `digibot.audit.audit_log`, which delegates to `digibase.audit.emit_event` (fleet-wide emitter, CHR-151 / #1193).
3. **Agent scheduler** — cron and continuous scheduling with durable lifecycle state (`start` / `stop` / `pause` / `resume`), YAML schedule definitions under `digibot/src/digibot/data/agents/`, and `digibot schedule status` for next-run visibility. Event-mode is modeled in the schema but not triggered yet.

A fourth, narrower concern landed with Phase C of digisearch monitors (#4065): the
`web-watch-tick` agent (continuous, 60s) drives digisearch's scheduled watches by
POSTing `/v1/monitors/tick` with a digikey service JWT — see Section 3.

Everything else in scope for digibot — a persistent gateway runtime with channel adapters, session manager, queue manager, WebSocket control plane, full agent registry (#217), and MCP skill integration — is deferred. The `digibot/skills/README.md` defines the `run_digigraph_workflow` skill contract as a Phase 0 placeholder; no runtime implements it yet.

**What is NOT implemented today:**
- OpenClaw Node.js runtime (any version)
- Channel adapters (Slack, Discord, Telegram, WhatsApp)
- Session manager and queue manager
- WebSocket control plane
- `run_digigraph_workflow` MCP skill execution
- Full agent registry (tools / output_sink) — schedule-only YAML today (#217)
- Event-triggered agent runs (schema only)
- Durable ADDM history across digiquant restarts (in-process deque today)
- Any HTTP API or REST health endpoint for digibot itself

---

## 2. Current Implementation State

### Source files

| File | Role |
|------|------|
| `digibot/__init__.py` | Package stub; notes OpenClaw integration is deferred |
| `digibot/__main__.py` | Entry point: imports `heartbeat_runner.main` and calls it via `raise SystemExit(main())` |
| `digibot/cli.py` | `digibot` console script — `heartbeat` and `schedule` subcommands |
| `digibot/heartbeat_runner.py` | Single-cycle heartbeat: pings `/health` on digigraph and digiquant, calls `/check_drift` with digikey bearer, triggers re-optimization when drift is reported, writes `HEARTBEAT.md` checklist-seen event |
| `digibot/audit.py` | Thin `audit_log()` wrapper → `digibase.audit.emit_event` (JSONL + optional `AUDIT_SINK_URL`) |
| `digibot/schedule_schema.py` | Pydantic v2 schedule models + YAML loader for agent definitions |
| `digibot/cron.py` | Standard 5-field cron parse + next-fire calculation |
| `digibot/scheduler.py` | Scheduler: lifecycle, persistence, isolated ticks, status rows |
| `digibot/monitors_tick.py` | `run_due_monitors()` — POSTs digisearch `/v1/monitors/tick` with a digikey service JWT (#4065) |
| `digibot/src/digibot/data/agents/*.yaml` | Example schedule-focused agent definitions, shipped in the wheel (includes `web-watch-tick.yaml`) |
| `digibot/skills/README.md` | Skill contract definition for `run_digigraph_workflow` (Phase 0 contract only, no implementation) |
| `digibot/src/digibot/data/HEARTBEAT.md` | Checklist document probed by the heartbeat, shipped in the wheel; documents four check categories and the 7-day unattended run milestone. The runner never parses it — it only logs `heartbeat_checklist_seen` when the file is found |

### Heartbeat runner behaviour

`python -m digibot` executes one cycle and exits with code 0 when every health ping
reported healthy, and code 1 when any of them did not (`return 0 if all(results.values())
else 1`). An unhandled exception is a separate failure — a traceback, not a status code.
In Docker, the heartbeat service wraps this in a shell loop:

```
while true; do python -m digibot; sleep 1800; done
```

One cycle does the following in sequence:

1. `run_heartbeat()` — HTTP GET to `{DIGIGRAPH_URL}/health` and `{DIGIQUANT_URL}/health` with a 5-second timeout; logs one `heartbeat` audit event with per-service OK/detail fields.
2. `_check_drift_and_reoptimize()` — HTTP GET to `{DIGIQUANT_URL}/check_drift?strategy_id=<REOPTIMIZE_STRATEGY>`; if `drift_detected` is true in the response body, logs `reoptimize_triggered`, then POSTs to `{DIGIQUANT_URL}/run_optimize`; logs `reoptimize_completed` or `reoptimize_failed`.
3. `HEARTBEAT.md` presence check — `_heartbeat_checklist_path()` probes an operator copy first: `{DIGI_WORKSPACE}/HEARTBEAT.md`, `{DIGI_WORKSPACE}/digibot/src/digibot/data/HEARTBEAT.md`, then `{DIGI_WORKSPACE}/digibot/docs/HEARTBEAT.md` for a pre-#365 checkout. If none exists it uses the copy packaged in the wheel, resolved through `importlib.resources`, which is what an installed image hits. If one is found, it logs `heartbeat_checklist_seen` with its path. The file is never parsed.

Drift checks are **auth-blocked**, not logic-blocked: without a digikey bearer (`digikey_bearer_token()`), the runner logs `drift_check_skipped` and never calls `/check_drift`. With a bearer and sufficient Sharpe history (≥3 observations via backtests), `/check_drift` may return `drift_detected: true` and trigger re-optimization.

### Audit log behaviour

`audit_log()` in `digibot/audit.py` is a thin wrapper around
`digibase.audit.emit_event` (heartbeat event types and payload shapes are
unchanged — format migration is out of scope for #1193):
- Creates parent directories if missing (`ensure_dir` / `Path.mkdir`).
- Writes one JSON line per call, UTF-8 encoded, newline-terminated.
- Default path: `digiquant/results/audit/events.jsonl` (overridden by `AUDIT_LOG_PATH`).
- Redacts payload keys containing `password`, `api_key`, `token`, or `secret` (case-insensitive substring match, recursive) by replacing values with `"[REDACTED]"`.
- If `AUDIT_SINK_URL` is set, makes a fire-and-forget `POST` with `Content-Type: application/x-ndjson`; sink failures are swallowed (local JSONL write already succeeded).

---

## 3. API Surface

### Today

| Surface | Description |
|---------|-------------|
| `python -m digibot` | CLI entry point; runs one heartbeat cycle and exits |
| `digibot heartbeat` | Same single-shot heartbeat via the `digibot` console script |
| `digibot --version` | Prints the package version and exits (argparse `--version`) |
| `digibot schedule status` | Lists agents, lifecycle, and next run times |
| `digibot schedule start\|stop\|pause\|resume <agent>` | Lifecycle controls |
| `digibot schedule tick` | Process due jobs once (supervisor / test entry) |
| `AUDIT_LOG_PATH` (JSONL file) | Append-only event log written via `digibase.audit.emit_event` (component wrappers call it) |
| `AUDIT_SINK_URL` (HTTP POST) | Optional remote audit mirror (NDJSON); best-effort, no auth, no retry |
| `DIGIBOT_AGENTS_DIR` | Optional override for agent YAML directory (default `digibot/src/digibot/data/agents`, packaged in the wheel) |
| `DIGIBOT_SCHEDULER_STATE` | Optional path for durable scheduler JSON (default `{DIGI_WORKSPACE}/.digibot/scheduler_state.json`) |

digibot has **no HTTP server of its own**. It only calls outbound HTTP (digigraph `/health`, digiquant `/health`, digiquant `/check_drift`, digiquant `/run_optimize`, digisearch `/v1/monitors/tick`, optional `AUDIT_SINK_URL`).

### Phase C monitor tick surface (#4065)

| Surface | Description |
|---------|-------------|
| `digibot/src/digibot/data/agents/web-watch-tick.yaml` | Continuous schedule definition: `interval_seconds: 60`, `enabled: true` |
| `digibot schedule start web-watch-tick` | Supervisor bootstrap; `start` is idempotent while the agent is RUNNING (re-arms, exit 0) and exits 2 only on a real `SchedulerError` |
| `digibot schedule tick` | Runs the due `web-watch-tick` agent → `digibot.monitors_tick.run_due_monitors()` |
| `digibot.monitors_tick.run_due_monitors` | POSTs `{DIGISEARCH_URL}/v1/monitors/tick`; returns `{"runs": n, "failed": m}` |
| `DIGISEARCH_URL` | Target base URL; explicit arg → env → `http://127.0.0.1:8002` default (trailing `/` normalized, blank env falls through) |

`run_due_monitors` mints its bearer with the landed `digibase.service_auth.get_service_jwt`
(a function-local, fully qualified lazy import — no module-top import, no local
alias), using `key_env="DIGIBOT_DIGIKEY_API_KEY"` (the heartbeat's provisioned
key), `digikey_url_env="DIGIKEY_URL"`, and `scopes=("digisearch:query",)`. An
explicit `bearer_token` argument skips minting entirely (tests / callers that
already hold a token). The POST uses a 120s httpx client timeout and
`raise_for_status()`: transport and auth failures **raise** rather than
returning an empty tick, the scheduler persists them as the agent's
`last_status="error"` + `last_error`, and `digibot schedule tick` prints the
failed outcome. Only `web-watch-tick` maps to this runner; every other agent name
falls through to the scheduler's `default_agent_runner`, which raises
`AgentRunnerNotConfiguredError` instead of recording a no-op `ok` (#3881). The helper aggregates the
route's `{"runs": [MonitorRun...]}` payload into counts, where `failed` counts
runs with `status == "failed"` (per-watch failures are isolated inside digisearch
and still come back as stored runs).

### Planned (deferred)

| Surface | Description |
|---------|-------------|
| OpenClaw Node.js gateway | WebSocket control plane, REST health endpoints, skill invocation surface |
| `run_digigraph_workflow` MCP skill | POST `{DIGIGRAPH_URL}/workflow` with user prompt; return result in chat |
| Channel adapter webhooks | Slack Events API, Discord interactions, Telegram webhook, WhatsApp cloud API |
| REST health endpoint | `GET /health` for gateway liveness (not yet implemented) |

---

## 4. Data Model

### Audit event (JSONL)

Every line written by `digibase.audit.emit_event` (Pydantic `AuditEvent`) is a JSON object with the following schema:

```
{
  "ts":         "<ISO-8601 UTC timestamp>",       // always present
  "event_type": "<string>",                        // always present
  "agent_id":   "<string>",                        // always present (may be empty)
  "payload":    { ... },                           // always present (may be empty dict)
  "key_prefix": "<string>",                        // optional; digikey correlation
  "tenant":     "<string>",                        // optional; digikey correlation
  "project_id": "<string>",                        // optional; digikey correlation
  "jti":        "<string>",                        // optional; digikey JWT ID
  "path":       "<string>"                         // optional; HTTP path that triggered the event
}
```

Optional fields are omitted entirely when empty; they are not written as `null`.

### Heartbeat event payload

For `event_type = "heartbeat"`, the `payload` object contains:

```
{
  "digigraph_url":    "<string>",
  "digigraph_ok":     <bool>,
  "digigraph_detail": "<string>",   // HTTP status code or error reason
  "digiquant_url":    "<string>",
  "digiquant_ok":     <bool>,
  "digiquant_detail": "<string>"
}
```

### ADDM-triggered re-optimization events

| `event_type` | `payload` keys |
|---|---|
| `reoptimize_triggered` | `strategy_id`, `reason` (always `"addm_drift"`) |
| `reoptimize_completed` | `run_id` |
| `reoptimize_failed` | `error` |
| `reoptimize_skipped` | `error` (e.g. `"DIGIQUANT_DATA_DIR required"`) |

### digikey correlation fields

When digigraph validates a JWT and emits an audit event, it may pass `key_prefix`, `tenant`, `project_id`, and `jti` into `audit_log()`. These fields allow post-hoc correlation of audit lines with the issuing API key or JWT without embedding the full token. The heartbeat runner does not currently populate these fields.

### Agent schedule definition (YAML)

Schedule-focused agent YAML under `digibot/src/digibot/data/agents/` (or `DIGIBOT_AGENTS_DIR`):

```yaml
name: example-cron
description: optional
schedule:
  mode: cron          # cron | continuous | event
  cron: "*/30 * * * *"
  interval_seconds: 60  # required for continuous
  event_name: on_foo    # required for event (trigger not wired yet)
  enabled: true
```

### Scheduler state (JSON)

Persisted at `DIGIBOT_SCHEDULER_STATE` (default `{DIGI_WORKSPACE}/.digibot/scheduler_state.json`):

```json
{
  "agents": {
    "example-cron": {
      "lifecycle": "running",
      "next_run_at": "2026-08-27T12:30:00+00:00",
      "last_run_at": "2026-08-27T12:00:00+00:00",
      "last_status": "ok",
      "last_error": null,
      "pending": false
    }
  },
  "updated_at": "2026-08-27T12:00:01+00:00"
}
```

On restart, running agents whose `next_run_at` is overdue (or marked `pending`) are re-queued immediately so missed ticks are not dropped.

---

## 5. Internal Architecture

### Heartbeat runner loop

```
[cron / Docker shell loop]
        |
        | every 1800s
        v
  python -m digibot
        |
        v
  heartbeat_runner.main()
        |
        +-- run_heartbeat()   [returns a per-service dict; main() exits 1 if any value is not OK]
        |       |-- HTTP GET {DIGIGRAPH_URL}/health  (timeout 5s)
        |       |-- HTTP GET {DIGIQUANT_URL}/health  (timeout 5s)
        |       `-- audit_log("heartbeat", ...)
        |
        +-- _check_drift_and_reoptimize()
        |       |-- HTTP GET {DIGIQUANT_URL}/check_drift?strategy_id=...  (timeout 5s)
        |       |   [skipped if no digikey bearer; else real Z-score check]
        |       |-- if drift_detected:
        |       |       audit_log("reoptimize_triggered", ...)
        |       |       HTTP POST {DIGIQUANT_URL}/run_optimize  (timeout 60s)
        |       |       audit_log("reoptimize_completed" | "reoptimize_failed", ...)
        |       `-- if not drift_detected: return (no-op)
        |
        `-- HEARTBEAT.md presence check
                `-- if file exists: audit_log("heartbeat_checklist_seen", ...)
```

### Audit event flow

```
Any component (digibot / digigraph / digiquant)
        |
        v
  audit_log(event_type, agent_id, payload, ...)
        |
        +-- redact secrets in payload (key substring match)
        +-- build event dict with ts, event_type, agent_id, payload, optional digikey fields
        +-- open(AUDIT_LOG_PATH, "a") → write JSON line + "\n"
        |
        `-- if AUDIT_SINK_URL:
                HTTP POST AUDIT_SINK_URL (timeout 3s, swallow exception)
```

There is no queue, no buffer, and no batching. Each call opens, appends, and closes the file. Concurrent writes from multiple processes to the same path are subject to OS-level append atomicity (safe on Linux ext4/XFS but not guaranteed on all network filesystems).

### HEARTBEAT.md-driven checklist

`digibot/src/digibot/data/HEARTBEAT.md` defines four check categories: service health, portfolio/strategy drift, security, and macro/data. The heartbeat runner does not parse the checklist; `_heartbeat_checklist_path()` probes `{DIGI_WORKSPACE}/HEARTBEAT.md`, the operator's copy under the mounted repo, a pre-#365 `digibot/docs/HEARTBEAT.md`, then the copy packaged in the wheel, and logs a `heartbeat_checklist_seen` event for the first one found. All actual checklist logic is encoded in Python, not driven from the Markdown file. The file functions as documentation and a human-readable record of intent, not as executable configuration.

### ADDM detection (auth-gated, in-process history)

`_check_drift_and_reoptimize()` calls digiquant `GET /check_drift` with a digikey JWT. When no bearer is available, it logs `drift_check_skipped` (operators often misread this as “ADDM stub”). digiquant runs rolling Sharpe Z-score logic in `addm.py`; history is in-process until persisted. When `drift_detected` is true, the runner POSTs `/run_optimize` with a hardcoded symbol list (`["AAPL", "MSFT", "GOOGL"]`) — replace with strategy registry positions in a follow-up. See Section 12 for persistence and symbol wiring.

### digibot → digisearch monitor tick (#4065)

```
[docker compose heartbeat command / supervisor]
        |
        | bootstrap once:  digibot schedule start web-watch-tick || exit 1
        | background loop: python -m digibot; sleep 1800
        | foreground loop: digibot schedule tick; sleep 60
        v
  Scheduler.tick()  [digibot/scheduler.py]
        |
        | due RUNNING agent -> runner=_dispatch_agent(agent)
        v
  cli._dispatch_agent  ->  "web-watch-tick"
        |
        v
  digibot.monitors_tick.run_due_monitors()
        |
        | POST {DIGISEARCH_URL}/v1/monitors/tick
        | Authorization: Bearer <service JWT>
        |   (digibase.service_auth.get_service_jwt, DIGIBOT_DIGIKEY_API_KEY,
        |    DIGIKEY_URL, scopes=("digisearch:query",))
        v
  digisearch tick_due_watches  ->  {"runs": [MonitorRun...]}
        |
        v
  {"runs": n, "failed": m}  ->  scheduler persists last_status / last_error
```

The YAML file only marks the schedule `enabled`; lifecycle still defaults to
STOPPED, so the bootstrap `schedule start` is what makes `tick()` pick the agent
up. The 1800s heartbeat loop is preserved as its own background process; the 60s
tick loop is the container's foreground supervisor. The `|| exit 1` bootstrap
turns a real failure (missing agents dir, bad YAML) into a loud container exit
instead of a silent no-op tick.

---

## 6. Security Analysis

### Current posture

**Loopback-only by default.** All service ports in `docker-compose.yml` are bound to `127.0.0.1`. The heartbeat container has no published port at all. There is no digibot-owned network surface to attack remotely in the current implementation.

**No public interface.** digibot makes only outbound HTTP calls to digigraph, digiquant, and digisearch on the internal Docker network (`http://digigraph:8000`, `http://digiquant:8001`, `http://digisearch:8002`). It does not listen on any port.

**Audit log append-only.** The audit file is opened with `"a"` mode (append). There is no delete or overwrite path in `audit.py`. The Docker heartbeat service mounts the audit directory as a writable volume (`./digiquant/results/audit:/audit`); the workspace is mounted read-only (`.:/workspace:ro`).

**Secret redaction.** `audit_log()` redacts payload keys containing `password`, `api_key`, `token`, or `secret` by case-insensitive substring match before writing to disk or forwarding to `AUDIT_SINK_URL`. This protects against accidental inclusion of credentials in heartbeat payloads.

**Filesystem least privilege.** The heartbeat Docker container mounts the workspace read-only. It only requires write access to the audit volume. No broker keys, LiteLLM master keys, or digikey secrets are passed to the heartbeat environment by default.

**Human gates.** `SECURITY.md` mandates explicit user confirmation for all irreversible actions (live trades, fund transfers, email sends). Automated re-optimization (backtest/optimize only) may run when drift is detected; live execution remains behind a human gate.

### OpenClaw CVE-2026-25253 context

CVE-2026-25253 disclosed a one-click RCE pathway in the OpenClaw runtime: a malicious web page could pivot through a victim's browser tab to exfiltrate the gateway's auth token and achieve remote code execution on the host. Since digibot does not yet run OpenClaw, this CVE does not affect the current codebase. However, it is the primary reason `SECURITY.md` mandates container isolation, loopback-only binding, and Tailscale/Cloudflare Tunnel for any remote access before OpenClaw integration proceeds.

### ClawHavoc campaign context

The ClawHavoc campaign identified over 800 malicious skills in the public ClawHub registry (approximately 20% of the marketplace), many delivering the Atomic macOS Stealer (AMOS). digibot's `digibot/skills/README.md` defines a custom `run_digigraph_workflow` skill. This skill must be implemented as a local, internally-audited skill — never sourced from ClawHub or any third-party registry — when OpenClaw integration proceeds.

### Hardened deployment requirements

Per `SECURITY.md`:
- Run the gateway in an isolated container or VM with no host-network access.
- Bind only to loopback; use Tailscale or Cloudflare Tunnel for remote access.
- Apply AppArmor or seccomp profiles to restrict syscalls available to the gateway container.
- digikey JWTs (not static API keys) must authenticate all service-to-service calls.
- MCP tools exposed by digiquant are read-only by default; no MCP skill may have fund-transfer rights without human gate configuration.

### Audit sink risk

`AUDIT_SINK_URL` is posted to without authentication headers. Any secret that survives the redaction step (e.g., a key whose name does not contain `password`, `api_key`, `token`, or `secret`) would be transmitted in plaintext to an arbitrary URL. Operators must ensure `AUDIT_SINK_URL` uses HTTPS, and consider adding bearer auth support before enabling this in production.

---

## 7. Scalability Analysis

### Single-instance heartbeat runner

The heartbeat runner is a single-process, single-threaded Python script with no horizontal scaling mechanism. One instance per deployment is both the current reality and the intended design for the monitoring use case. There is no distributed locking, no leader election, and no consensus protocol. Running multiple instances against the same `AUDIT_LOG_PATH` would produce duplicate heartbeat events and concurrent file writes (see Section 5 note on append atomicity).

### JSONL log rotation

`audit.py` has no log rotation logic. On a long-running deployment with frequent audit events (every MCP call and workflow run is intended to be logged), the file grows without bound. There is no `maxBytes`, no `backupCount`, and no external rotation hook. Operators must configure logrotate or an equivalent tool externally. The Docker Compose setup mounts `./digiquant/results/audit` as a host directory, making host-side logrotate feasible but not automated.

### Remote audit sink

The `AUDIT_SINK_URL` integration is fire-and-forget with a 3-second timeout and no retry, no backpressure, and no local queue. Under network partition or sink unavailability, audit events are silently dropped from the remote mirror while the local JSONL log continues to grow. For regulatory compliance (FINRA 2026 audit trail requirements), silent drop at the remote sink is a liability. The local JSONL remains the authoritative record, but operators relying on the remote sink for real-time monitoring or SIEM ingestion will experience gaps. See Section 12(b) for the recommended retry-with-backoff fix.

### Future Node.js gateway concurrency model

The planned OpenClaw Node.js gateway is an event-loop-based runtime suited to concurrent WebSocket sessions and I/O-bound channel adapter work. The queue manager subsystem (per-session serialization) is necessary to prevent race conditions when multiple channel messages arrive for the same session simultaneously. CPU-bound work (strategy computation) is delegated to digiquant via HTTP rather than executed in the gateway process.

---

## 8. Performance Analysis

### Heartbeat interval

The Docker shell loop sleeps 1800 seconds (30 minutes) between cycles. The sleep value is hardcoded in the Docker Compose `command` field, not driven by an environment variable. Adjusting it requires editing `docker-compose.yml`.

### JSONL append cost

Each `audit_log()` call opens the file, writes a single line, and closes it. For the heartbeat use case (one event per 30 minutes), this is negligible. For high-frequency audit paths (every MCP tool call in a busy digigraph workflow), the repeated `open/write/close` cycle on a high-concurrency service is a potential bottleneck. A buffered async write or a logging handler with `RotatingFileHandler` would be more appropriate at scale.

### Audit sink HTTP round-trip

The remote sink POST has a 3-second timeout. On each `audit_log()` call, if `AUDIT_SINK_URL` is set, the caller blocks for up to 3 seconds waiting for the HTTP response before continuing. In a synchronous FastAPI handler, this adds up to 3 seconds of latency to every audited request if the sink is slow or unreachable. The silent exception swallow means the caller is unaware of the delay cause. A non-blocking (fire-and-forget via a background thread or async task) implementation would eliminate this latency.

### Health check HTTP round-trip

Both health checks in `run_heartbeat()` have a 5-second timeout. The total worst-case blocking time per heartbeat cycle is 75 seconds: 5s + 5s for the two health checks, 5s for `/check_drift`, and up to 60s for `/run_optimize` if drift is detected. For a 30-minute interval daemon this is acceptable.

---

## 9. Integration Points

### digigraph

The heartbeat runner polls `{DIGIGRAPH_URL}/health` (default `http://127.0.0.1:8000`) via HTTP GET. In Docker, this resolves to the `digigraph` service container on the internal network. The heartbeat service declares `depends_on: digigraph: condition: service_healthy` in `docker-compose.yml`, so it will not start until digigraph's health check passes.

digigraph and digiquant use their own thin `audit_log` wrappers over the same `digibase.audit.emit_event` emitter (not `digibot.audit`). The `AUDIT_LOG_PATH` environment variable is set to `/audit/events.jsonl` in the `digigraph` and `heartbeat` service definitions, and both mount the same host directory (`./digiquant/results/audit`), so audit lines from all sources converge in one file.

### digiquant

The heartbeat runner polls `{DIGIQUANT_URL}/health` (default `http://127.0.0.1:8001`) and calls `/check_drift` and `/run_optimize`. The heartbeat service declares `depends_on: digiquant: condition: service_healthy`.

digiquant also writes to the same `AUDIT_LOG_PATH` (`/app/results/audit/events.jsonl` in its container, which maps to the same host path).

### digikey

digikey correlation fields (`key_prefix`, `tenant`, `project_id`, `jti`) are optional parameters on `audit_log()`. They are populated by digigraph when it validates a digikey JWT and emits a workflow audit event. The heartbeat runner does not populate these fields. The heartbeat service's `/health` pings carry no digikey authorization; the Phase C monitor tick is its one digikey-authenticated call **to digisearch** — it mints a service JWT from `DIGIBOT_DIGIKEY_API_KEY` to reach digisearch `/v1/monitors/tick` (Section 3). Its digiquant calls (`/check_drift`, `/run_optimize`) also carry a digikey service JWT from `digikey_bearer_token()`.

### Optional AUDIT_SINK_URL

Any HTTPS endpoint accepting NDJSON POSTs can serve as a remote audit mirror. No standard authentication is implemented; the caller must trust the network path or add a reverse proxy with auth. Candidates include a self-hosted Loki instance, a cloud SIEM, or a simple append-only HTTP collector.

---

## 10. Docker and MCP Composition

### Docker Compose heartbeat profile

The heartbeat service runs under the `heartbeat` profile and is not started by the default `docker compose up`:

```
docker compose --profile heartbeat up -d
# or
make up-heartbeat
```

The service builds from `digibot/Dockerfile` (`python:3.12-slim` + editable
`digibase`/`digibot` installs, so the `digibot` console script is on `PATH`),
mounts the full workspace read-only at `/workspace`, and runs the
bootstrap-then-loops command:

```sh
# `schedule start` is idempotent when the agent is already running (exit 0,
# re-arms it), so `|| exit 1` turns only real bootstrap failures into a loud exit.
digibot schedule start web-watch-tick || exit 1
while true; do python -m digibot; sleep 1800; done &
while true; do digibot schedule tick; sleep 60; done
```

Scheduler state persists on the `digibot_state:/state` named volume
(`DIGIBOT_SCHEDULER_STATE=/state/scheduler_state.json`) because the workspace
mount itself is read-only, and the scheduler is pointed at the mounted YAML
definitions with `DIGIBOT_AGENTS_DIR=/workspace/digibot/src/digibot/data/agents`.
The image carries the same definitions as package data (`digibot/data/agents/`,
#365); compose prefers the mounted copy so an operator edit takes effect
without a rebuild. The monitor store side is digisearch's `digisearch_monitors`
volume — see `digisearch/ARCHITECTURE.md` §10.

### Environment variables

| Variable | Default | Purpose |
|----------|---------|---------|
| `DIGIGRAPH_URL` | `http://127.0.0.1:8000` | digigraph base URL for health and workflow calls |
| `DIGIQUANT_URL` | `http://127.0.0.1:8001` | digiquant base URL for health, drift check, and optimize |
| `AUDIT_LOG_PATH` | `digiquant/results/audit/events.jsonl` | Destination for JSONL audit events |
| `AUDIT_SINK_URL` | (unset) | Optional remote NDJSON sink URL |
| `DIGI_WORKSPACE` | `.` | Directory searched for `HEARTBEAT.md` |
| `REOPTIMIZE_STRATEGY` | `mean_reversion_tech` | Strategy ID passed to `/check_drift` and `/run_optimize` |
| `DIGIQUANT_DATA_DIR` | (unset) | Required by `/run_optimize`; skips re-optimization if missing |
| `DIGIBOT_AGENTS_DIR` | `digibot/src/digibot/data/agents` | Directory of agent schedule YAML files |
| `DIGIBOT_SCHEDULER_STATE` | `{DIGI_WORKSPACE}/.digibot/scheduler_state.json` | Durable scheduler lifecycle / next-run state |
| `DIGISEARCH_URL` | `http://127.0.0.1:8002` | digisearch base URL for the monitor tick (`run_due_monitors`; compose sets `http://digisearch:8002`) |
| `DIGIBOT_DIGIKEY_API_KEY` | (unset) | Machine API key exchanged for the tick's digikey service JWT; missing ⇒ `ServiceAuthError` surfaces as the agent's `last_error` |
| `DIGIKEY_URL` | `http://127.0.0.1:8005` | digikey base URL for the heartbeat's drift bearer (`digikey_bearer_token`, which defaults it; a missing *API key* yields `drift_check_skipped`). The monitor tick's `digibase.service_auth.get_service_jwt` has no default here and raises `ServiceAuthError` when it is unset |

In Docker Compose, `DIGIGRAPH_URL`, `DIGIQUANT_URL`, and `DIGISEARCH_URL` are overridden to use internal service names (`http://digigraph:8000`, `http://digiquant:8001`, `http://digisearch:8002`).

### Future MCP server for `run_digigraph_workflow`

The planned skill contract in `digibot/skills/README.md` describes a single MCP skill that POSTs to `{DIGIGRAPH_URL}/workflow`. When OpenClaw is integrated, this will require:
1. A running OpenClaw Node.js process as the gateway.
2. A registered custom skill that calls digigraph with a digikey-scoped Bearer token.
3. `DIGIGRAPH_URL` set to the internal Docker network address of the `digigraph` service.
4. The skill registered in the OpenClaw workspace file, not sourced from ClawHub.

No MCP server exists in the `digibot` package today.

---

## 11. Phase 2+ Gaps and Roadmap

### OpenClaw Node.js gateway (Phase 1, currently deferred)

The core gap is the absence of any gateway runtime. The five planned subsystems are:

| Subsystem | Status | Notes |
|-----------|--------|-------|
| Channel adapters (Slack, Discord, Telegram, WhatsApp) | Not started | Each adapter normalizes inbound messages to a common event schema |
| Session manager | Not started | Resolves sender identity; isolates multi-user conversation context |
| Queue manager | Not started | Serializes runs per session; prevents concurrent-agent race conditions |
| Agent runtime (OpenClaw) | Not started | Assembles workspace context from Markdown/YAML; executes skills |
| WebSocket control plane | Not started | CLI and Web UI connections; human-in-the-loop gate interface |

### MCP skill integration

The `run_digigraph_workflow` skill contract is defined but not implemented. When integrated, it needs digikey JWT-based auth on the digigraph call, not a hardcoded or unauthenticated request.

### ADDM persistence and symbol wiring

The re-optimization trigger and Z-score drift detector exist in digiquant (`addm.py`); gaps are durable history, heartbeat `current_sharpe`, and strategy-specific symbols instead of the hardcoded AAPL/MSFT/GOOGL list. See Section 12 recommendation (a).

### Self-healing loops

Future work includes ensemble model updates driven by FinRL-Meta and GPU-accelerated parallel simulation. None of that is implemented. The re-optimization trigger in `heartbeat_runner.py` is the only self-healing mechanism today; it fires only when digikey auth is configured and digiquant has enough Sharpe history for the strategy.

### Log rotation and remote audit durability

Neither log rotation nor retry logic for the remote audit sink is implemented. These are operational gaps that affect both the Phase 3 codebase and any future scaled deployment.

---

## 12. Redesign Recommendations

The following recommendations address specific, concrete gaps in the current implementation. They are prioritized by operational risk.

### (a) Persist ADDM history and wire strategy symbols

digiquant already implements rolling Sharpe Z-score drift in `addm.py`. Next steps: persist history across restarts, pass `current_sharpe` from the heartbeat when available, replace the hardcoded `["AAPL", "MSFT", "GOOGL"]` symbol list with active strategy positions from digiquant's registry, and optionally add severity bands before triggering re-optimization.

### (b) Add retry with exponential backoff to the remote audit sink

The current `except Exception: pass` block in `audit_log()` silently discards all delivery failures to `AUDIT_SINK_URL`. For FINRA 2026 compliance, the audit trail must be durable. Add a small in-memory retry queue (3 attempts, 1s/2s/4s backoff) running on a background thread. If all retries fail, emit a `WARN` log to stderr (never to the audit file, to avoid recursion) and increment a `audit_sink_failures_total` counter exposed via `GET /v1/status` (once digibot has an HTTP surface). Until then, write the failure count to a dedicated side-channel file (e.g., `audit_sink_errors.jsonl`).

### (c) Implement log rotation for the JSONL audit file

Add a `RotatingFileHandler`-style wrapper around the audit file write. Cap individual files at 100 MB with 10 backups (`events.jsonl`, `events.jsonl.1`, ..., `events.jsonl.10`). Alternatively, use a `TimedRotatingFileHandler` equivalent with daily rotation and 90-day retention to satisfy Regulation S-P and FINRA recordkeeping requirements. The current `open/write/close` pattern can be replaced with Python's `logging.handlers.RotatingFileHandler` targeting a `logging.Logger`, or a thin custom wrapper that checks `os.path.getsize()` before each append.

### (d) Use digikey JWT for all service calls in the OpenClaw gateway

The planned `run_digigraph_workflow` skill must not call digigraph with a hardcoded or unauthenticated token. The OpenClaw gateway should be provisioned with a machine API key (`dgk_live_` prefix) from digikey at startup. Each skill invocation should exchange that key for a short-lived JWT (`POST /v1/oauth/token`) and send it as `Authorization: Bearer <jwt>` on the digigraph call. This enforces the same digikey allowlist and audit trail that governs digichat and other BFFs. Without this, the gateway becomes a privilege-escalation surface: any connected channel user could trigger arbitrary digigraph workflows without authentication.

### (e) Add a channel adapter abstraction registry

Rather than hard-coding channel-specific logic in the OpenClaw gateway, define a `ChannelAdapter` abstract base class (or Protocol) with a standard `ingest(raw_message) -> NormalizedEvent` interface. Register adapters in a dict keyed by channel name. Adding WhatsApp or email then requires only: (1) implement `WhatsAppAdapter(ChannelAdapter)`, (2) add it to the registry, (3) set the corresponding env vars for the webhook URL. No changes to the session manager, queue manager, or agent runtime are needed. This also makes it straightforward to unit-test each adapter in isolation without running the full gateway.

### (f) Publish structured health events to a topic rather than only appending to JSONL

The heartbeat runner currently writes health results only to a local file. For real-time monitoring and alerting, health events should additionally be published to a Redis pub/sub channel (e.g., `digi:heartbeat`) or POSTed to a webhook (`HEARTBEAT_WEBHOOK_URL`). Downstream consumers (a Grafana alerting rule, a Slack notifier, a PagerDuty integration) can then react to health failures within seconds rather than waiting for a human to inspect the JSONL file. The local JSONL remains the authoritative durable record; the pub/sub channel is ephemeral and used only for real-time fan-out. Redis is already referenced in the stack (`redis:7-alpine` under the `litellm-cache` profile), so adding a pub/sub publish to the heartbeat runner requires no new infrastructure dependency.
