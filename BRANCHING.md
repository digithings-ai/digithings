# Branching model

This repository defines a specific branch taxonomy, and the thing that enforces
it is **`git push`**. `.git/hooks/pre-push` admits exactly the patterns below and
refuses everything else, so in a checkout that has the hook installed this page
is mechanically true. Understand the caveat before relying on it: that hook is a
local, **untracked** file. `.git/` is never part of the repository, so a fresh
clone does not get it, and nothing server-side replaces it — a branch whose name
is outside the taxonomy then pushes fine and waits for review instead. With the
hook, the refusal is immediate; without it, review is the enforcement.

There is no tracked copy to point at either: the `scripts/hooks/pre-push.sh` this
page used to cite, installed by `make hooks-install`, is not in this repository,
and no branch-naming ruleset is applied on GitHub. The last applied ruleset,
`module-branch-protection` (on `module/**`), went with the retired module tier
(#6751); check with `gh api
repos/digithings-ai/digithings/rulesets?includes_parents=true`. The payload for
one does exist at `scripts/github-rulesets/01-branch-naming.json` and is kept in
step with the tables here by hand — see [What is not allowed](#what-is-not-allowed)
for how far it has drifted from the hook.

Everything below describes the hook's behaviour. `.git/hooks/pre-push` is the
file to read; when this page and that file disagree, the hook is what runs.

Rulesets are not the whole picture. `main` and `develop` also carry **classic
branch protection**, which the rulesets endpoint does not report at all — see the
table below, and query `…/branches/<name>/protection` before concluding a branch
is unguarded.

## Draft branches

Draft work stays on a local branch cut from `develop`. It is not part of the taxonomy below. Promoting a draft means copying its tip onto a `task/` or `release/` branch and opening a pull request. See [Source control](docs/agents/source-control.md#the-local-forge-first).

## Two-tier branching model

```
main  ←  develop  ←  task/<N>-<slug>
```

- **`task/<N>-<slug>`** branches from `develop` (`make task ISSUE=N` reads the base from `scripts/project_routing.json`, which routes every component to `develop`). PRs target `develop`.
- **`develop`** is the integration branch and the default branch. Every change lands here first.
- **`main`** is what is released. `develop` promotes to `main` through a reviewed PR.

Per-component releases do not need their own branches: release-please versions each component from `develop` by path and tags the release.

The `module/<component>` integration tier was retired in November 2026 (#6751). It drifted behind `develop`, added a review-and-merge hop to every change, and gave release-please nothing it lacked. Do not recreate `module/*` branches; the hook's taxonomy has no arm for the prefix, so a push of one is refused outright, and on a clone without the hook the only check is review — send one back if you see it.

## Long-lived branches


**Org production clocks** live in the Cloudflare Worker `digithings-cron` (`apps/digithings-cron`); the default branch stays `develop`.

| Branch | Purpose | Protection |
|--------|---------|------------|
| `main` | What is actually deployed / released. | PR required (**0** approvals), no force-push, no deletion. One required status check: `Every commit reaching main was reviewed`. Linear history is **not** enforced. |
| `develop` | Integration branch — merge target for every task PR. Also the repo's **default branch**. | No force-push, no deletion. **No PR gate** — `required_pull_request_reviews` is `null`, so unlike `main` a pull request is not required server-side. Three required checks, `strict: true` — so a PR that *is* opened must be up to date with `develop` before it can merge. |
| `release/vX.Y.Z` | One per **released** version, cut from `main` at the release commit and tagged there. The maintenance line for that exact version — features accumulate on `develop`, not here, and the branch is never deleted. | No protection rule yet — force-push and deletion are *possible*; see [Enforcement gaps](#enforcement-gaps-verified-2026-08-19). Treat them as append-only regardless. |

Neither branch is unguarded locally. `.git/hooks/pre-push` refuses a push to
`main` unless `ALLOW_MAIN_PUSH=1`, and to `develop` unless
`ALLOW_DEVELOP_PUSH=1`, and both guards sit *ahead* of the deletion skip, so
they cover `git push --delete` as well. On `develop` that hook is the only
guard: the branch has no server-side PR gate at all
(`required_pull_request_reviews` is `null`), so a direct push lands, and the
usual accident is a branch tracking `develop` upstream — the hook prints that
case and the repair, `git branch --set-upstream-to=github/<branch> <branch>`,
then push that branch. `main` carries classic protection on top of the hook: a
pull request is required (with zero required approvals) plus the `Every commit
reaching main was reviewed` check.

## Short-lived branches

| Pattern | Use | Example |
|---------|-----|---------|
| `task/<N>-<slug>` | A backlog task tied to GitHub Issue #N. `make task ISSUE=N` creates this branch from `develop`. | `task/42-latency-metric` |
| `claude/<slug>` | Work driven by Claude Code outside the task system. | `claude/guardrail-hooks` |
| `codex/<slug>` | Work driven by ChatGPT Codex. | `codex/refactor-rag-chunker` |
| `cursor/<slug>` | Work driven by Cursor Agent. | `cursor/docs-migration` |
| `copilot/<slug>` | Work driven by GitHub Copilot. | `copilot/fix-import-order` |
| `bot/<slug>` | Opened by a repo workflow, not a person. Live publishers are `agent-backlog-snapshot.yml` (`bot/agent-backlog-snapshot`) and `pipeline-provider-review.yml` (`bot/provider-review-*`). `project-stub-fields.yml` used to push `bot/stub-tsv-*` and was removed in #4919; those leftover refs stay deletable. | `bot/agent-backlog-snapshot` |
| `release-please--branches--develop--components--<component>` | The pattern stays so a leftover release-please ref can still be pushed. The `release-please-*.yml` workflows that used to create these branches were removed in #4919; none remain under `.github/workflows/`. | `release-please--branches--develop--components--digichat` |
| `chrizefan/<slug>` | Direct human commits by a named contributor (GitHub login). The hook's `CONTRIBUTOR_HANDLES` list holds exactly `chrizefan` today; a new handle is a hook edit, not a convention. | `chrizefan/vision-pass` |
| `feat/<slug>` | Feature work not bound to a single Issue. | `feat/model-picker` |
| `fix/<slug>` | Bug fix not bound to a single Issue. | `fix/auth-retry` |
| `docs/<slug>` | Docs-only change (eligible for auto-merge via the `automerge-docs` label). | `docs/vision-update` |
| `chore/<slug>` | Tooling, CI, config. | `chore/bump-pydantic` |
| `revert/<slug>` | Reverting or rolling back an earlier change (e.g. a `git revert` of a merged PR, or restoring paths to a known-good commit). Name what is being undone. | `revert/digiquant-to-7de39ec9a` |
| `rescue/<issue>-<date>` | The branch `kit/bin/dt-worktree-rescue` pushes onto when it retires a worktree that still holds work. Not a human-created name — the helper produces it, so the taxonomy admits it or review raises it and the worktree is kept. The issue key is uppercase and a `-2`/`-3` suffix is added when the name is taken, so the arm is `rescue/[A-Za-z0-9-]+`. | `rescue/REF-1234-2026-10-21` |
| `DIG-<n>-<slug>` | A harness **execution workspace**. The harness checks the workspace out on `DIG-<n>-<title-slug>`, so this is not a branch a human creates — the taxonomy admits what the harness already produces, and review leaves it alone for that reason. See [Execution-workspace branches](#execution-workspace-branches-never-blanket-push) before pushing one. | `DIG-1122-pre-push-taxonomy-has-no-dig-slug-rule` |
| `change/<slug>` | A `sctl change` branch. **Local Forgejo only** — the hook admits it on the local forge remote and on no other, so it cannot be pushed to GitHub or the mirror. The slug's first character must be alphanumeric (`change/-foo` is refused). | `change/516-vibe-usage-http-source` |

Slugs: lowercase, dashes, no underscores. Numbers permitted.

Both tables are the hook's list — the short-lived patterns here plus `main`,
`develop` and `release/vX.Y.Z` above — with one rule that is
destination-dependent rather than a taxonomy arm: `origin/<slug>` drafts go only
to the Origin `/local` endpoint, and are refused on GitHub, on the mirror and on
the local forge. The hook that holds all of it is the untracked
`.git/hooks/pre-push`, so "refused" below means "refused in a checkout that
installed the hook"; a clone without it defers to review.

`git push` refuses any branch name outside that list. `orch-rebase/<slug>` is the
usual casualty — it matches no arm, and no `--no-verify` push should be the fix.
The replacement is `change/<slug>` on the local forge (`sctl change`, and note it
is **local-Forgejo-only**: re-home onto `task/<N>-<slug>` before anything that
needs a GitHub pull request), or `task/<N>-<slug>` when an Issue exists.

### Execution-workspace branches: never blanket-push

A `DIG-<n>-<slug>` branch is a **workspace**, not a unit of work. It accumulates
whatever commits the agents working in it produce, which routinely includes
commits belonging to other issues, merges of other people's PRs, and copies of
changes that already landed on `develop` by another route.

So `git push` on such a branch is not a save operation — it publishes the whole
accumulation. Concretely, on the REF-47 workspace (snapshot taken 2026-10-04,
REF-1122): one of its commits, `6d3789d9a` (a REF-361 docs change), was a *stale
duplicate* — the same change had reached `develop` by another route, squash-merged
as `6c0de7e89` through PR #5094, so the two copies do not share a sha or a
patch-id. The stale copy *deleted* the REF-258 inventory row and the entire
REF-526 section that `develop` had gained since. Measured against `develop` at
that point, the workspace branch deleted 166 lines and added 19 to
`docs/ops/SECRETS_INVENTORY.md` — 185 changed lines carrying nothing but the loss
of what `develop` already had.

Two safe shapes:

- **Re-home the commits** onto a branch whose whole history is yours — normally
  `task/<N>-<slug>` or `feat/<slug>` — and push that. This is the normal path.
- **Push an explicit per-commit refspec** when you only want to preserve a
  specific commit on the workspace branch without moving its tip, e.g.
  `git push origin <sha>:refs/heads/<taxonomy-legal-name>`.

Avoid the third path: cherry-picking the same commits onto a legal branch
*without* dropping the local ones is how a patch ends up on two refs with
different SHAs. That happened on REF-47.10 (`b6a3154d6`/`9b90f2a1c` locally,
`99e3d8618`/`8cc861931` remotely, identical patch-ids). Two patch streams mean
"which ref holds this fix?" has two answers and the contract review is in no
ref at all.

## Adding a human contributor

Human branches use the contributor's handle as the namespace: `chrizefan/fix-login`,
never a bare `fix-login`. The handle has to be one the hook already knows, or the
push is refused before it leaves the machine.

Registering a new handle is an edit in three places that are meant to agree:
`CONTRIBUTOR_HANDLES` in the local `.git/hooks/pre-push`, a row in the table
above, and `scripts/github-rulesets/01-branch-naming.json` if that payload is
still being kept in sync. The hook holds exactly one handle today, `chrizefan`,
so `alice/fix-login` is refused at push time, not merely queried in review.

There is no *applied* server-side counterpart to update either. The payload at
`scripts/github-rulesets/01-branch-naming.json` exists and declares a regex, but
nothing has ever applied it to the GitHub repo (see the drift note under
[What is not allowed](#what-is-not-allowed)), `origin` has no branch-naming
ruleset to edit, and the single-file path this section used to cite,
`scripts/github-ruleset.json`, does not exist.

## Cutting a release

> **Parked modules** (see [docs/PARKED_MODULES.md](docs/PARKED_MODULES.md)) stay on `develop` and are never cut into `main` or a `release/` branch.

`develop` accumulates features; `main` is production. A release is **promoted to
`main` first**, and only then gets its own branch — one per version, cut from
`main` at the released commit:

```bash
git checkout develop
git pull
# the version bump lands on develop first: merge the release-please PR (or, for
# a hand bump, commit it on develop together with the tag — see RELEASES.md).
# Merging it is what makes release-please cut `digichat-v2.3.2` on develop.
gh pr create --base main --head develop --title "chore: promote develop to main"
gh pr merge --merge                              # PR into main: human on the cutover
git checkout main
git pull
git checkout -b release/v2.3.2                   # this version's maintenance line
git push -u origin release/v2.3.2
```

The tag already exists by this point — release-please cuts `digichat-vX.Y.Z` on
`develop` when the bump lands there, and that is the release moment (it is also
what dispatches the digichat image publish). Promoting `develop` brings the
tagged commit into `main`'s history, so the release branch is cut from `main`
while being tree-identical to the tag.

The branch is **not** where the release is stabilised: by the time it exists,
that version is already on `main` and deployed. Its job is to keep carrying
fixes for *that* version after `main` has moved on — pinned clients (self-host
stacks, clients pinned on `ghcr.io/digithings-ai/digichat:v0.9.3`) keep consuming it.

Do not delete the branch when the next release ships. There is one branch per
released version, and the older ones are the reason you can still patch them.

## Patching a release

A patch release continues the chain of its version — a new branch off the
previous one, so the branch name always equals the version it carries:

```bash
git checkout -b release/v2.3.3 release/v2.3.2
# apply the fix, bump the version to 2.3.3, commit
git tag digichat-v2.3.3
git push origin release/v2.3.3 digichat-v2.3.3   # a human-pushed digichat tag publishes the image
```

The fix then has to reach `develop`, in every case — release-please reads
`develop`, so a fix that only lives on the release branch is clobbered by the
next promotion:

```bash
git checkout develop
git cherry-pick <fix-sha>                        # the fix, never the version bump
```

Never merge the release branch into `main`: its version bump would take
production backwards (or fork the version line). Production picks the fix up the
normal way, through the next `develop` → `main` promotion, which now carries the
cherry-pick.

If production has to be patched before that promotion — only meaningful while
`main` is still on the same line, `2.3.x` — cherry-pick the *fix* into a
`fix/<slug>` branch off `main`, PR it into `main` (human on the cutover), and
cherry-pick the same fix onto `develop`. Still never the version bump.

A caveat on images: a human-pushed `digichat-vX.Y.Z` tag publishes the digichat
image, but the Python service images publish only on a push to `main`
(`publish-service-images.yml`), so a patch that is never promoted ships no
service image.

## Deleting a stale branch

Any contributor can delete their own short-lived branches after the PR lands:

```
git push origin --delete <branch>
git branch -d <branch>                          # local
```

**Branches with no PR are not covered by this section.** A branch that nobody
merged and nobody referenced is *stranded*. The separate policy this page used to
point at — `docs/ops/branch-hygiene-policy.md` — is not in this repository, so the
rule is the convention plus the two measuring tools that do exist:
`scripts/branch_restart_check.py` compares a branch's unmerged patches with work
still in flight, and `scripts/branch_age_warning.py` reports the age of a branch's
tip. `.git/hooks/pre-push` calls both on a branch push: the restart check can
refuse one that rebuilds work already in flight, and the age warning prints
without ever blocking. Run them by hand before disposing of a branch: one whose
patches have all landed or been dropped is safe to delete, and one holding unique
patches is its owner's call, with the reason written down.
`delete_branch_on_merge` remains the prevention side.

`main` and `develop` are protected server-side against deletion. Release
branches are policy-protected — one per released version, and an old one is the
only way to patch a client still pinned to it — but that is not yet enforced
server-side; see the gap note below.

**Deletions are exempt from the name check**, deliberately and by name: the hook
tests for an all-zero local sha and skips the taxonomy arm, because a ref that
predates a tightening of the taxonomy, or one a workflow created outside it, must
still be deletable — refusing the delete only strands the branches the rule meant
to discourage. That is not hypothetical: until #2463 the hook checked the name
first and exited before it reached the deletion skip, so
`git push origin --delete bot/stub-tsv-2459` failed with a name-taxonomy error and
no server-side cause, and `bot/*` refs had piled up on the GitHub repo behind it
(~100 as of 2026-08-18; #2465 reaped them on 2026-08-19 and bot/* heads remained).

The exemption covers the name check and nothing else. The `main` and `develop`
guards run ahead of it, so deleting either needs `ALLOW_MAIN_PUSH=1` /
`ALLOW_DEVELOP_PUSH=1`, and the server refuses both regardless — deleting a
protected branch is not an accident a local check should be the only guard
against.

## What is not allowed

- Branch names outside the taxonomy — refused at push time by the untracked
  `.git/hooks/pre-push`, and by nothing else: no branch-naming ruleset is applied
  on GitHub, so a clone that never installed the hook defers to review. The one
  hard proof the JSON was never applied was the
  `release-please--branches--*--components--*` refs: they were live on GitHub while
  the hook rejected them locally, which meant the bot had pushed a name no server
  rule blocked. The taxonomy now admits that pattern (see the table above), so that
  evidence is gone — don't read a fresh push of a legal name as proof the JSON got
  applied in the meantime. (The `bot/*` refs were never proof either way:
  `bot/<slug>` is in the taxonomy.)

  **Known drift, left unedited on purpose** — the payload and the hook disagree in
  both directions. `scripts/github-rulesets/01-branch-naming.json` admits
  `maintainer/<slug>` and `(ci|security|grokbot|ops)/<slug>`, which the hook
  refuses, and it has no `chrizefan/<slug>` arm, which the hook admits. The hook is
  what runs at push time; keep the JSON in sync with the table above if you touch
  it, so applying it later doesn't reject refs this document calls legal.
- Force-pushes to `main` or `develop` — blocked server-side.

## Enforcement gaps (verified 2026-08-19)

Two protections this document previously asserted are not actually configured.
Both are a human call to close — changing branch protection is a settings
change, not a docs change:

- **`release/v*` has no protection rule.** Only the `main` and `develop`
  patterns exist, so a release branch can be force-pushed or deleted by anyone
  with write access — and that now matters more than it used to: since a
  release branch is a shipped version's only maintenance line, losing one means
  a pinned client can no longer be patched at all. Protecting `release/**`
  (no force-push, no deletion) is intended, and the payload already exists in
  `scripts/github-rulesets/04-protect-releases.json`; applying it is a
  repo-settings change, so it needs a human, not this document.
- **`main` requires no *approval*.** `required_approving_review_count` is `0`, so
  a PR into `main` can be merged by whoever opened it. Its one required status
  check is `Every commit reaching main was reviewed` — the review-coverage gate in
  `scripts/check_review_coverage.py` — which asserts each commit in the range was
  reviewed at its own task PR, and clears on a label. Nothing requires CI green
  beyond that check.

  (This bullet previously said `main` requires no status checks at all, on the
  strength of `gh api …/rulesets` returning nothing for it. That endpoint does not
  report classic protection; `…/branches/main/protection` does.)
