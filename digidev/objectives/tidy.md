# Objective: tidy

**Goal:** every repo in one place, and every leftover either archived with a manifest or knowingly
left alone. Nothing is destroyed.

## Evidence

- `digidev survey`: `duplicates` (repos sharing a remote URL), `orphan_worktrees` (a registration
  whose directory is gone), `scratch` (`.agent-tmp`, `.digidev`, with bytes and file counts).
- `dependents` per repo: what is keyed to its absolute path — harness project memory, live worktrees,
  IDE recents. Moving a repo orphans all of it, so the count goes in the diffstat line.
- For each duplicate group, one subagent compares the checkouts and returns `git log -1`,
  `status --porcelain`, and the unpushed commit count for each. The copy holding unpushed work is
  never the one to discard.
- For each orphan, `git worktree list --porcelain` says whether the registration or the directory is
  the lie. That decides between `move` and `prune`.

## Ask

- One directory for all repos, or keep the current layout? Default: `~/Code/<repo>`, flat, one
  directory per repo, worktrees inside it under `.worktrees/`.
- Anything you want moved that survey did not list? Default: nothing beyond the survey output.
- What counts as abandoned? Default: no commit in 180 days, no remote, clean tree.
- Archive the scratch directories, or leave them? Default: archive what is over 30 days old, leave
  the rest.

## May write

Write a plan of `move`, `archive` and `prune` actions, then `digidev apply PLAN --dry-run`: one line
per action, with its cost. `prune` drops worktree registrations whose directory is already gone; it
never deletes a directory. `archive` moves the bytes to `~/.digidev/archive/<run>/` and records the
move in the run commit, so `digidev undo` can bring them back.

## Refuses

- `rm`, and any removal that is not an archive with a manifest.
- Removing anything the developer did not name.
- Moving a repo with a dirty tree, unpushed commits, or a live worktree until that work is committed
  or archived first.
- Choosing the canonical copy when two duplicates have diverged: report the divergence and ask.
- Moving a repo whose `dependents` list the developer has not seen.

## Consent

One dry-run diffstat, one line per move: what moves, where it goes, its `dependents` cost. It ends
with the undo command. Approve all, some, or none: a rejection changes the plan, not the outcome of
the run.

## Done when

- `digidev survey` reports zero orphan worktrees, and no duplicate group is left unresolved: one
  path per remote, the others archived with a manifest.
- `digidev undo <run-id>` on the last run restores every path. Run it, check the paths, re-apply.
- Scratch bytes are stated before and after, and the archived manifests are named in the report.
