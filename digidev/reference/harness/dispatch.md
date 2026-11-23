<!-- EXAMPLE — how a child is dispatched, per harness. Copy to <repo>/docs/agents/dispatch.md. -->
# Dispatch per harness

The brief and the return line are the same everywhere; only the primitive differs.

| Harness | A child runs as | Consequence |
|---|---|---|
| Claude | the `Agent` tool | a subagent inherits the session; brief it as a child |
| Codex | `spawn_agent` | child threads, same brief format |
| Cursor | a background agent | a background agent is a thread, not a subagent |
| Google Antigravity | the Agent Manager | parallel agents are threads, not subagents; same brief |
| Grok | nothing | orchestrator mode falls back to manual threads, same brief |

A harness with no subagent changes nothing about the brief, only where the work runs. Digidev
setup parallelizes independent children; tiers and usage live in the playbook budget gate.
