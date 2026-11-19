# Agent file and workspace convention

Applies to every agent and automation that writes files in a digidev workspace (coding agents, orchestrators, schedulers, bots). Copy this file as-is into agent defaults. Keep product names that start with digi lowercase. Keep secrets, tokens and private customer names out of files, paths, commits and issues.

## 1. Where to write

| You are producing | Write it here |
|---|---|
| Source changes | a branch in a worktree, outside the main checkout of `<workspace>/<repo>` |
| A new worktree | the tool's own worktree directory, or `<workspace>/.worktrees/<repo>/<slug>` |
| Throwaway output (renders, probes, test dumps, temporary clones) | `<workspace>/scratch/YYYYMMDD-<topic>/` |
| A brief or handoff | `<records>/briefs/YYYYMMDD-<topic>/` |
| A review or verdict | `<records>/reviews/YYYYMMDD-<topic>/` |
| A plan or approval record | `<records>/plans/YYYYMMDD-<topic>/` |
| A report, audit or inventory | `<records>/reports/YYYYMMDD-<topic>/` |
| A cleanup report or applied log | `<records>/cleanup/YYYYMMDD-<topic>/` |
| Logs | `<records>/logs/<tool>/YYYYMMDD-<name>.log` |
| Files kept for the record | `<archive>/YYYYMM-<topic>/` |
| Things waiting in quarantine | `<quarantine>/YYYYMMDD-<topic>/` |

The workspace root may hold `AGENTS.md`, `CLAUDE.md` and `CONVENTION.md`.

## 2. Never

- Write loose files into the home directory or the workspace root. The only loose files allowed in the workspace root are `AGENTS.md`, `CLAUDE.md` and `CONVENTION.md`.
- Create repo-name sibling folders in the workspace root, or create worktrees and clones directly in the home directory.
- Write secrets, tokens, env files or keys into briefs, logs, scratch or archive. Record a path and a size.
- Write into another tool's state directory except through that tool.
- Leave a worktree on a branch whose commits exist nowhere else.

## 3. Naming

- Date prefix on every folder you create: `YYYYMMDD-<topic>` (or `YYYYMM-<topic>` in the archive). Use the date the work started.
- `<topic>` is a short lowercase slug with hyphens. Include the issue or PR number when one exists (`20261118-pr-35-fix`).
- One folder per task. Put that task's briefs, notes and logs in it.
- Log files carry the date in the name and are plain text.

## 4. Clean up when you finish

1. Push the branch and confirm it: the working tree is clean and `git rev-list HEAD --not --remotes --count` prints 0.
2. Call `git worktree remove <path>` without `--force`. When it cannot be done cleanly, leave it and say so in the handoff.
3. Build output you created (`node_modules`, `.venv`, `dist`, `.next`, caches) in a worktree you are leaving is a proposal. Leave that output in worktrees still in use.
4. Move anything worth keeping from `<workspace>/scratch/<your folder>` to the right home in section 1. The rest of that scratch folder waits for the sweep.
5. Write a one-line handoff entry: what you created, where it lives, and what you proposed.

## Sweeper (section 5)

The weekly sweep proposes removal after 7 days (3 for tool-managed). It lists candidates. It does not carry them out.

- Scratch: 7 days. Logs: 30 days. Briefs, reviews and plans: 90 days, then archive. Reports and cleanup logs: 12 months. Archive: 12 months, then ask.
- A clean, fully pushed worktree idle for 7 days is a proposal. A worktree the tool itself manages is a proposal after 3 days. A dirty or unpushed worktree is listed for a human and stays in place.
- Removal, merge or purge needs an explicit per-item OK from the project owner. That OK is an explicit human OK.
- No force-push.

## 6. What an owner OK may cover

The sweep may still propose any candidate in section 5. An explicit per-item OK may be carried out only for a clean, fully pushed worktree, build artifacts and caches that rebuild from a lockfile, byte-identical duplicates verified by checksum, or an empty folder. A dirty or unpushed worktree stays in place. Anything else waits in quarantine. Log every proposal and every quarantine placement with the path, the size and the evidence you checked.
