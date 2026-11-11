<!-- EXAMPLE — hub sections for orchestrator mode. Append to <repo>/AGENTS.md under the body from hub/body.md. -->
## Working mode: orchestrator

One long-running session per project plans, dispatches, integrates and reviews. It writes no
feature code itself, which keeps its context on the plan instead of the diff.

## Dispatch

| Work | Where it runs |
|---|---|
| Reading, searching, one bounded edit, one test | an in-session subagent |
| Anything needing a branch, a PR or more than two files | a child thread, own worktree |

A child never spawns children and never merges; if it needs either, the brief was wrong and the
work is split here. No two children own one file, and the orchestrator holds that line at
dispatch, which is the only moment it can be held.

## Child brief

Four fields and no prose beyond them: the goal in one sentence, the files it owns, what it
depends on, and the one command that says it is done. Hand over paths, not content.

Report back in one line: `PR <url>, head <sha>, checks <state>`. A child that cannot fill that
line has not finished, whatever else it says.

## Integration

The orchestrator runs the gate on the child's head, then asks a fresh reviewer for a verdict
bound to that revision. Both green, and it merges. A failed child is re-briefed with the failure
pasted in, never finished by the orchestrator — a rescue in the hub is how a hub stops being thin.

## Cold read

A session given only this file should answer: what must a child brief contain, and how does a
child report done? If it cannot, the hub is not finished.
