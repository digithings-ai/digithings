---
title: digidev
type: module
status: reviewed
created: 2026-06-15
tags:
  - support
  - devtools
---
# digidev
> A drop-in agentic-coding workflow kit — structured tasks, a quality gate, guardrails, and connectors to the tools you already use.

## What it is

digidev is a drop-in kit that turns any codebase — fresh or existing — into one where AI coding agents (Claude Code, Copilot, Cursor) work consistently. Install it and your agents get a versioned profile interview, a structured task playbook, a dry-run/apply/undo consent flow backed by a git store, per-component onboarding docs, and a `verify` probe suite. A 4-dimension self-scoring gate, PreToolUse guardrails, and generated MCP configuration are planned, not shipped.

digidev does not replace your tools — it layers on top of them. The core workflow (survey → plan → dry-run → apply → verify) runs with zero integrations; connector generation is planned.

## The problem it solves

Agentic coding fails in predictable ways: agents don't know what to work on, they write to the wrong files, and they re-discover the codebase every session. Teams paper over this with ad-hoc prompts that don't compound. digidev packages the hard-won conventions — backlog, dry-run consent, worktree-per-task isolation, conventional commits — into something installable in minutes.

## How it fits in the ecosystem

digidev is the developer-infrastructure product line of digithings, distinct from the agentic-stack services. This monorepo dogfoods it: the playbook, the apply/undo store, the profile interview, and the `verify` checks here *are* digidev. It is also the most directly portable component — it installs onto repositories that use none of the other digithings modules, which makes it a low-friction front door to the ecosystem.

## Capabilities — Current

Shipped and in active use (the CLI, its git store, and the playbook):

- Structured agent-task backlog with execution-tier dispatch (Copilot / Cursor / Claude)
- Per-component `AGENTS.md` plus a root onboarding doc
- Conventional-commit enforcement and worktree-per-task isolation
- Bundled subagents and skills (spec-writer, component-router, finish-task, triage, and more) — deliberately no bundled PR-review subagent; that's left to the harness's own review tooling (Bugbot, an in-session fan-out, or a review plugin) to avoid competing review paths
- Dry-run/apply/undo consent flow, a versioned profile interview, and a `verify` probe suite

## Capabilities — not yet built

Direction of travel; none of these are present in this tree today:

- A 4-dimension self-scoring gate (Security / Quality / Optimization / Accuracy) with rubrics
- Claude Code PreToolUse guardrails — hook scripts that block unsafe operations
- Generated `.mcp.json` for the team's existing tools (Jira, Linear, Slack, Notion, Supabase, GitLab, GitHub Issues) — digidev only inventories MCP servers today
- An install wizard plus an interactive `AI_SETUP.md` walkthrough
- A `make score` gate in this monorepo

## Capabilities — 12-month roadmap

- Broader connector coverage as new MCP servers stabilise
- A curated marketplace of premium agents and skills as paid add-ons
- Tighter feedback loop between the scoring gate and CI triage
- Versioned, upgradable installs so adopting repos can pull kit improvements cleanly

## Open source vs. proprietary

**Open (MIT/Apache):** the digidev kit core — task backlog, onboarding docs, the dry-run/apply/undo flow, and the base subagents/skills. The scoring gate, guardrail hooks and connector generation are planned additions to the open core.

**Proprietary (commercial):** premium agents and skills offered as paid add-ons, and any managed/hosted digidev offering. The kit is the open front door; the premium agent library is the upsell.
