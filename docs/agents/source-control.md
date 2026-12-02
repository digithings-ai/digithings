# Source control

How a change travels from a working tree to a shared branch.
`main ← develop ← module/<component> ← task/<N>-slug`.

Remotes are named by **role**, not by a fixed string. Run `git remote -v` on this
clone before assuming names: the **forge remote** (often `local`) is the working
surface; the **publication remote** (often `github`), if present, is where
published history goes. This clone may have only the forge remote.

## Harness identity

Forge pushes use a user named for the **harness**, not the model: `t3-code`,
`cursor-agent`, `claude-agent`, and so on. Set `SCTL_FORGE_IDENTITY` to that user
before `git push` / `sctl forge`. Tokens are read by `scripts/dt-secrets` (exact-name `digithings-agent.*` Keychain items first, then the mapped file under `~/.config/digithings/forgejo-tokens/<user>.token`). Never store a token in the repo.

## The local forge first

Check before any git or GitHub operation — `200` means iterate on the forge;
anything else means it is not running on this host, so the forge flow below is
inert and the host's existing PR flow (if any) applies unchanged:

```bash
curl -s -m 2 -o /dev/null -w "%{http_code}" http://localhost:3000/api/healthz
```

When it is up:

```bash
sctl change new --id REF-1234-fix-thing --owner <seat> --base refs/remotes/local/develop
git checkout change/REF-1234-fix-thing        # or: git worktree add … that branch
# edit, commit
sctl forge open --change REF-1234-fix-thing --base develop
sctl review record --change REF-1234-fix-thing --from-forge --pr <N>
sctl publish --change REF-1234-fix-thing --target develop --dry-run
sctl publish --change REF-1234-fix-thing --target develop
```

- Record the review from the forge PR with `--from-forge --pr <N>`. A hand-typed
  `--verdict approved` is a local note; `publish` expects a forge-backed verdict.
- The reviewer must be a seat that did not write the change, and the verdict
  names the head it covers — a verdict on an older head is not coverage of this
  one.
- The check `publish` runs is the one in `.sctl.yml`:
  `bash scripts/sctl-publish-gate.sh`. `--dry-run` runs it and pushes nothing;
  never `--skip-tests` past a red gate.
- Never push to `develop` or `main` by hand. Never `git stash` (banned
  repo-wide — commit or `sctl durable snapshot`).
- If this clone has no publication remote, say so and leave the change on the
  forge; do not invent a `github` remote.

### Cursor Cloud clones

On a Cursor cloud clone, `origin` is often `origin.cursor.com` and exists only
so those agents can work: nothing is published from it and no pull request is
opened from an `origin/<slug>` branch. Scope that behaviour to Cursor clones;
other clones name remotes differently.

## GitHub access (when a publication remote exists)

A seat gets GitHub through the broker: a daemon on a dedicated account mints a
GitHub App installation token per run, scoped to the one repo the ticket names,
and revokes it when the run ends. `gh` on this machine may be the shim
(`scripts/dt_broker/ghshim.py`), which asks the broker per call and points
`GH_CONFIG_DIR` at an empty directory so the host's config cannot answer for it.

- A refusal exits **76** and prints the reason: an enforced refusal, not a bug.
  Do not retry it, do not look for a bypass, and do not put the run back on the
  host credential yourself — the rollback flag (`app` | `host`) is Chris's.
- Exit 69 means the broker is not answering; 70 that the shim cannot do its job.
  Neither is a reason to fall back.
- `gh api -f body=@file` sends the literal `@file`. The shim expands a `@path`
  field value for `-f`/`-F` and refuses a bare path body; read the file yourself
  if you write the call without the shim.

Install and policy live under `docs/ops/` when present on this tree; if the
broker docs are absent, treat exit 76/69/70 as above and stop.

## Azure: the `az` guard

Any `az` command that exits **78** with `az guard: REFUSED` is an enforced
refusal, not a bug. Do not retry it, do not look for a bypass, do not re-argue
the rule. There is no bypass flag and no bypass environment variable.

## Worktrees

Task worktrees live at `.worktrees/task/N-slug/` — create with `make task ISSUE=N`,
remove with `scripts/worktree_task.sh remove N` after the PR merges. Hand-run
worktrees stay untracked: pass `--no-track` to `git worktree add -b …`. Never
leave detached temp worktrees under the repo root.

## Branching model

`make task ISSUE=N` cuts `task/N-slug` from the right base. Task branches PR into
their module branch, module branches into `develop`. Never do module-specific
work on `develop` directly.

`scripts/project_routing.json` maps each `component:` label to its base branch.
Three route straight to `develop` (as does `default`): `component:root`,
`component:digivault`, `component:website`.

**A task branch must be cut from a current base.** `make task` fetches first,
branches from the fetched remote base, and refuses a `module/*` base that is
behind `develop`. `WORKTREE_TASK_OFFLINE=1` and
`WORKTREE_TASK_ALLOW_STALE_MODULE=1` are loud detours.

Branch names must follow [`BRANCHING.md`](../../BRANCHING.md). Nothing in this
repository blocks a push on the name, so a name that misses is fixed before the
merge.

## Merging

Day-to-day work merges on the **local forge**, not on GitHub. GitHub is
promotion-only: forge tip → GitHub when a batch is ready.

Forge flow:

1. `sctl forge open` (or the forge UI) opens the PR.
2. **Review is encouraged** (fresh-context `/review` or equivalent), not a
   merge gate. Post findings as a Forgejo review when you do review. Prefer a
   footer `session: <harness>/<id>` (and the harness login) for traceability
   only — identity does not gate merge.
3. Required Actions context `Public CI / gate (pull_request)` is green.
4. **Merge on Forgejo** (UI, API, or auto-merge). Do not `git push` onto a
   protected `develop` / `main`.

Branch ladder: feature → forge `develop` (staging / final verification) →
forge `main` when ready → promote that tip to GitHub.

Agents may merge a merge-ready PR into a stacked `module/*` base on the forge.
Always stop before merging to `main`, before a release-please cut, and before
auth / live-trading / human-gate paths. Draft-only or "do not merge" from the
user also stops the merge.
