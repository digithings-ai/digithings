# Digi Heartbeat Checklist (Phase 3)

**Purpose:** The heartbeat agent only checks that this file exists — it never parses it. A found file produces one `heartbeat_checklist_seen` audit event with its path; the checklist below is for humans and for the future agent runtime. It enables checklist-driven tasks without human intervention (see root [SECURITY.md](../../SECURITY.md)).

## 1. Service health

- [ ] Ping digigraph `/health` (DIGIGRAPH_URL)
- [ ] Ping digiquant `/health` (DIGIQUANT_URL)
- [ ] If any unhealthy: log to audit and optionally alert (Phase 3: log only)

## 2. Portfolio / strategy (when live)

- [ ] Check ADDM drift (`GET {DIGIQUANT_URL}/check_drift?strategy_id=…`, needs a digikey bearer)
- [ ] If drift detected: trigger re-optimization (`POST {DIGIQUANT_URL}/run_optimize`; needs `DIGIQUANT_DATA_DIR`, else `reoptimize_skipped`)
- **v0.1:** drift is real, not a stub — the runner GETs `/check_drift` and POSTs `/run_optimize`. Without a digikey bearer it logs `drift_check_skipped`; drift only fires once the strategy has Sharpe history (≥3 observations).

## 3. Security checklist (every run)

- [ ] Confirm services bound to loopback only (config review)
- [ ] No unapproved MCP skills loaded (when OpenClaw integrated)

## 4. Macro / data (optional)

- [ ] Evaluate macro events or data freshness (Phase 3: placeholder)

---

**How to run (Phase 3):** From repo root with stack up:
```bash
export DIGIGRAPH_URL=http://127.0.0.1:8000
export DIGIQUANT_URL=http://127.0.0.1:8001
export AUDIT_LOG_PATH=./digiquant/results/audit/events.jsonl
python -m digibot
```
Or schedule via cron (e.g. every 30 min). With Docker: `docker compose --profile heartbeat up -d` or `make up-heartbeat`.

## 7-day unattended run (Phase 3 milestone)

To run the stack for 7 days without manual intervention:

1. Start with heartbeat: `docker compose --profile heartbeat up -d` (or `make up-heartbeat`).
2. Ensure `digiquant/results/audit` is persisted (default compose volume).
3. Set `REOPTIMIZE_STRATEGY` in the heartbeat service if you use ADDM drift → re-optimize (drift needs a digikey bearer and Sharpe history; without `DIGIQUANT_DATA_DIR` the re-optimize step logs `reoptimize_skipped`).
4. No live trading without human gates (SECURITY.md). Monitor audit log and health as needed.
