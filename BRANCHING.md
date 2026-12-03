# Branching model

This repository defines a specific branch taxonomy. Its source of truth is
[`config/branch-taxonomy.json`](config/branch-taxonomy.json): one JSON entry per
admitted name shape, and the destinations — GitHub, the local forge — that admit
it. Everything that copies the taxonomy is checked against that file by
`python3 scripts/branch_taxonomy.py verify`: the tables below, the GitHub payload
at `scripts/github-rulesets/01-branch-naming.json`, and the hook that asks
`scripts/branch_taxonomy.py check` about a name — and judges the destination and
the content of the push itself — before it leaves the machine.

Neither of the two things that enforce it is applied everywhere:

- **`git push`**, through the tracked hook `scripts/hooks/pre-push`. It is in the
  repository, so a fresh clone has it; a checkout still has to wire it into git
  once, with `python3 scripts/install_hooks.py install`. That writes a small
  wrapper into the clone's own hooks directory (shared by its worktrees), and
  `python3 scripts/install_hooks.py status` says whether the wrapper is the hook
  git will actually run. In a checkout where `core.hooksPath` points at a hook
  directory outside the repository — DigiDev's overlay, for instance — the
  wrapper is **inert**, and the hook in that directory has to chain this one;
  `status` prints the line it needs. The overlay does not check branch names
  today, so there the refusal is review.

  `install` reports that case itself: it still writes the wrapper, prints the
  INERT notice with the chaining line, and exits **3**, so a script notices
  instead of reading a first-command success for a hook git never runs. `status`
  exits 0 only for EFFECTIVE, and reports **BROKEN** — also non-zero — for a
  wrapper that is a symlink or is not executable, since git ignores a hook it
  cannot execute. The installer never writes through a symlink: a symlinked
  `hooks/pre-push` or a symlinked `hooks/` directory is refused, and `--replace`
  replaces the link itself, leaving whatever it pointed at alone. Because the
  hooks directory is shared by every worktree while the hook it execs lives in
  the checkout, the wrapper refuses the push with a message naming that checkout
  when it has no executable `scripts/hooks/pre-push` — an older base — and says
  how to fix it.
- **Review**, everywhere the hook is not running. The GitHub payload is generated
  from the source file (`python3 scripts/branch_taxonomy.py render-ruleset`) but
  has **never been applied** to the GitHub repo, so nothing server-side rejects a
  name. Applying it is a repository-owner change, not a docs change. The last
  applied ruleset, `module-branch-protection` (on `module/**`), went with the
  retired module tier (#6751); check what is live with `gh api
  repos/digithings-ai/digithings/rulesets?includes_parents=true`.

When this page and `config/branch-taxonomy.json` disagree, `verify` fails and the
config wins. The hook judges the destination and the content of a push as well as
its name — the remote allow-list, the protected branches, live-trading edits and
secrets are all refused there — and the checks it does *not* make, a force-push
above all, are listed under [What is not allowed](#what-is-not-allowed).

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

The `module/<component>` integration tier was retired in November 2026 (#6751). It drifted behind `develop`, added a review-and-merge hop to every change, and gave release-please nothing it lacked. Do not recreate `module/*` branches; the taxonomy has no arm for the prefix, so a push of one is refused outright, and on a clone without the hook the only check is review — send one back if you see it.

## Long-lived branches


**Org production clocks** live in the Cloudflare Worker `digithings-cron` (`apps/digithings-cron`); the default branch stays `develop`.

| Branch | Purpose | Protection |
|--------|---------|------------|
| `main` | What is actually deployed / released. | PR required (**0** approvals), no force-push, no deletion. One required status check: `Every commit reaching main was reviewed`. Linear history is **not** enforced. |
| `develop` | Integration branch — merge target for every task PR. Also the repo's **default branch**. | No force-push, no deletion. **No PR gate** — `required_pull_request_reviews` is `null`, so unlike `main` a pull request is not required server-side. Three required checks, `strict: true` — so a PR that *is* opened must be up to date with `develop` before it can merge. |
| `release/vX.Y.Z` | One per **released** version, cut from `main` at the release commit and tagged there. The maintenance line for that exact version — features accumulate on `develop`, not here, and the branch is never deleted. | No protection rule yet — force-push and deletion are *possible*; see [Enforcement gaps](#enforcement-gaps-verified-2026-08-19). Treat them as append-only regardless. |

Both branches have a local guard again. The tracked hook refuses a push to `main`
without `ALLOW_MAIN_PUSH=1` and a push to `develop` without
`ALLOW_DEVELOP_PUSH=1`, and refuses deleting either on the same terms — a deletion
is exempt from the name check and from the content scans, never from those two
guards. The guard matters most for `develop`: it has no server-side PR gate at all
(`required_pull_request_reviews` is `null`), so a direct push to it lands, and the
usual accident is a branch tracking `develop` upstream — repair that with
`git branch --set-upstream-to=github/<branch> <branch>` and push that branch.
`main` is additionally guarded server-side by classic protection: a pull request is
required (with zero required approvals) plus the
`Every commit reaching main was reviewed` check.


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
| `chrizefan/<slug>` | Direct human commits by a named contributor (GitHub login). `config/branch-taxonomy.json`'s `contributors` list holds exactly `chrizefan` today; a new handle is an edit to that file, not a convention. | `chrizefan/vision-pass` |
| `feat/<slug>` | Feature work not bound to a single Issue. | `feat/model-picker` |
| `fix/<slug>` | Bug fix not bound to a single Issue. | `fix/auth-retry` |
| `docs/<slug>` | Docs-only change (eligible for auto-merge via the `automerge-docs` label). | `docs/vision-update` |
| `chore/<slug>` | Tooling, CI, config. | `chore/bump-pydantic` |
| `revert/<slug>` | Reverting or rolling back an earlier change (e.g. a `git revert` of a merged PR, or restoring paths to a known-good commit). Name what is being undone. | `revert/digiquant-to-7de39ec9a` |
| `rescue/<issue>-<date>` | The branch `kit/bin/dt-worktree-rescue` pushes onto when it retires a worktree that still holds work. Not a human-created name — the helper produces it, so the taxonomy admits it or review raises it and the worktree is kept. The issue key is uppercase and a `-2`/`-3` suffix is added when the name is taken, so the arm is `rescue/[A-Za-z0-9-]+`. | `rescue/REF-1234-2026-10-21` |
| `DIG-<n>-<slug>` | A harness **execution workspace**. The harness checks the workspace out on `DIG-<n>-<title-slug>`, so this is not a branch a human creates — the taxonomy admits what the harness already produces, and review leaves it alone for that reason. See [Execution-workspace branches](#execution-workspace-branches-never-blanket-push) before pushing one. | `DIG-1122-pre-push-taxonomy-has-no-dig-slug-rule` |
| `change/<slug>` | A `sctl change` branch. **Local Forgejo only** — its arm in `config/branch-taxonomy.json` carries the `local-forgejo` scope and no other, so it cannot be pushed to GitHub or the mirror. The slug's first character must be alphanumeric (`change/-foo` is refused). | `change/516-vibe-usage-http-source` |

Slugs: lowercase, dashes, no underscores. Numbers permitted.

Both tables are `config/branch-taxonomy.json`'s arms — the short-lived patterns
here plus `protected_exact` (`main`, `develop`) and `release/vX.Y.Z` above — with
two rules that are not taxonomy arms and live in the hook itself: an
`origin/<slug>` draft is refused anywhere but the Origin `/local` endpoint, and
that endpoint admits nothing but an `origin/<slug>` draft. "Refused" below means
"refused by `scripts/hooks/pre-push`"; a checkout where the wrapper is inert, or
never installed, defers to review.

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
never a bare `fix-login`. The handle has to be in the `contributors` list in
`config/branch-taxonomy.json`, or the push is refused before it leaves the machine
in a checkout running the hook.

Registering a new handle is an edit in two places: the `contributors` list, and a
row in the table above, which `verify` checks. The generated payload changes too —
add the handle, then run
`python3 scripts/branch_taxonomy.py render-ruleset > scripts/github-rulesets/01-branch-naming.json`,
which `verify` fails on until you do. The list holds exactly one handle today,
`chrizefan`, so `alice/fix-login` is refused at push time, not merely queried in
review.

There is no *applied* server-side counterpart to update either: nothing has ever
applied that payload to the GitHub repo, `origin` has no branch-naming ruleset to
edit, and the single-file path this section used to cite,
`scripts/github-ruleset.json`, does not exist.

## Cutting a release

> **DigiChat is on the moving `0.1.0` line (Chris, 2 Dec 2026).** Its release
> branch is the single moving `release/v0.1.0`, its tag is the moving
> `digichat-v0.1.0` (replaced at every cut, never `--force`: delete the ref, then
> push the new one), and `apps/digichat/package.json` stays `0.1.0` until the
> public release. The tag is not signed yet, but not for want of a prefix: the
> release signer (`scripts/release/sign_tag.py` in digithings-stack) admits the
> `digichat` prefix for this repo, and signing needs a session that holds the
> release identity, so the cut is listed as **needs signing** in
> `docs/release/v0.1.0.md`. The numbered `digichat-v2.x` examples below are
> history; no new numbered tag is cut.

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
tip. Both are arms of the tracked hook: a push it calls duplicate work is refused,
and the age warning is printed on the way past without ever blocking. Run either
by hand before disposing of a branch — one whose patches have all landed or been
dropped is safe to delete, and one holding unique patches is its owner's call,
with the reason written down.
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

The exemption covers the name check and the two content scans — a deletion has no
commit range, so there is nothing for the live-trading arm or gitleaks to read. It
does not cover the protected-branch guard: `git push origin --delete main` (or
`develop`) is refused locally without `ALLOW_MAIN_PUSH=1` /
`ALLOW_DEVELOP_PUSH=1`, and both are refused server-side regardless — deleting a
protected branch is not an accident a local check should be the only guard
against.

## What is not allowed

- Branch names outside the taxonomy — refused at push time by the tracked hook
  `scripts/hooks/pre-push`, and by nothing else: no branch-naming ruleset is
  applied on GitHub, so a clone that never installed the wrapper, or one where
  `core.hooksPath` overrides it, defers to review. The one hard proof the JSON was
  never applied was the `release-please--branches--*--components--*` refs: they
  were live on GitHub while the hook rejected them locally, which meant the bot had
  pushed a name no server rule blocked. The taxonomy now admits that pattern (see
  the table above), so that evidence is gone — don't read a fresh push of a legal
  name as proof the JSON got applied in the meantime. (The `bot/*` refs were never
  proof either way: `bot/<slug>` is in the taxonomy.)

  **Parity with the untracked hook.** This page used to describe the tracked hook
  as name-only and list its other arms as follow-ups. They are all in
  `scripts/hooks/pre-push` now, in the order the untracked file ran them, so
  installing it over that file drops no gate: the remote allow-list, the
  `origin/<slug>` draft rule, the protected-branch push/delete guards
  (`ALLOW_MAIN_PUSH`, `ALLOW_DEVELOP_PUSH`), the live-trading
  `Human-Approved-By:` trailer, the gitleaks scan, the restart check and the
  branch-age warning. Two differences are deliberate. A URL the allow-list refuses
  is refused before any name is judged, so the two cannot disagree in a way that
  lets a name through. And the name check *refuses* rather than warns when
  `python3` is missing — an unjudged name is not an admitted one — while the
  guards that were pure bash (allow-list, draft rule, protected branches,
  live-trading, gitleaks) still run without it. `maintainer/<slug>` and
  `(ci|security|grokbot|ops)/<slug>` are no longer admitted anywhere: they entered
  the generated payload through upstream syncs, were never documented here, and
  have no live refs.

  **Option-shaped names are refused.** git will create `refs/heads/-h` and
  `refs/heads/--help`, and both are outside the taxonomy. They are also the one
  shape that could be read as consent by accident: handed to an argument parser
  without `--`, `-h` prints usage and exits 0. So the hook passes the name after
  `--`, admits a push only when the checker both exits 0 *and* answers
  `admitted`, and `scripts/branch_taxonomy.py check` refuses any name beginning
  with `-` on its own.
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
