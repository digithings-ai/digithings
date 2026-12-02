# GitHub rulesets

Branch-protection rulesets for `digithings-ai/digithings`. They are desired
state only: applying one is a GitHub change reserved for the repository owner.

**Desired state, not live state.** `"enforcement": "active"` in a file says
nothing about the live repo. None of these four is applied there: the rulesets
applied on the repo are not these (`module-branch-protection` was retired with
the `module/*` branches), and they are maintained outside this directory because
their payloads name live ids and are applied by the repository owner. Nothing
server-side enforces the name taxonomy today. The client-side half is the tracked
hook `scripts/hooks/pre-push`, installed with
`python3 scripts/install_hooks.py install`, which refuses a name outside
`config/branch-taxonomy.json` — along with the destinations, protected branches,
live-trading edits and secrets the untracked hook it replaces used to guard —
where it is the hook git actually runs. Review is the enforcement everywhere else,
so treat a push whose name breaks `BRANCHING.md` as a review finding, not as
something a rule will stop.

That is a statement about rulesets, not about protection. `main` and `develop`
also carry **classic branch protection**, which the rulesets API cannot see —
`main` requires the status check `Every commit reaching main was reviewed`,
`develop` requires three checks with `strict: true`. Before concluding a branch
is unprotected, query the classic endpoint too:

```
gh api repos/digithings-ai/digithings/branches/main/protection
```

**`01-branch-naming.json` is generated.** Do not edit it by hand:
`config/branch-taxonomy.json` is the source of truth, and this file is its
`python3 scripts/branch_taxonomy.py render-ruleset` output. It leaves the
`main` and `develop` arms out of the regex on purpose, because
`conditions.ref_name.exclude` carves those refs out before the pattern runs; they
are the only names the pattern lacks that the taxonomy admits. Anything else
diverging is a bug, and `python3 scripts/branch_taxonomy.py verify` fails on it.

**Before applying `01-branch-naming.json`, audit the refs it would reject:**

```
git ls-remote --heads https://github.com/digithings-ai/digithings.git | sed 's|.*refs/heads/||'
```

Listing the repository's heads audits exactly the refs the GitHub ruleset sees.

`release-please--branches--develop--components--<component>`
is an arm of the pattern (#2557). `release-please-digichat.yml` and
`release-please-digiskills.yml` were removed in #4919, and nothing under
`.github/workflows/` pushes those refs now. The arm stays so an existing
branch of that shape still matches; targets other than `develop`
(e.g. `main`, or the retired `module/*`) stay rejected.

`bot/*` is the same class — `bot/[a-z0-9-]+` is an arm of the pattern, so the
refs `agent-backlog-snapshot.yml` and `pipeline-provider-review.yml` push are
legal on the way in. `project-stub-fields.yml` was removed in #4919. These
names were a cleanup backlog (#2465, now closed), never a rejection risk.

## Apply the branch rulesets

Read the two caveats below before running this — as written it changes `main`'s
merge policy.

```
for f in scripts/github-rulesets/0[1-4]-*.json; do
  gh api -X POST repos/digithings-ai/digithings/rulesets --input "$f"
done
```

- **`02-protect-main.json` carries `required_linear_history`, and `main` does not
  have one.** Live protection has `required_linear_history: false`, `BRANCHING.md`
  says linear history is not enforced, and GitHub `main` is full of merge commits
  from `develop` promotions. Applying this file blocks the promotion flow.
  Decide the policy first; do not adopt it as a side effect of a `for` loop.
- These are `POST`s, so re-running the loop against a ruleset that already exists
  creates a second one rather than updating it. Use the `PUT` form under
  **Update a ruleset**.

## Rulesets

| File | Purpose |
|------|---------|
| `01-branch-naming.json` | Generated from `config/branch-taxonomy.json`: regex enforcement of the taxonomy on all branches except `main` and `develop` (those two are excluded since they're exact-match, not pattern-based). |
| `02-protect-main.json` | `main`: block delete, block force-push, require linear history — the last of which contradicts the live merge-based history; see the caveat above. |
| `03-protect-develop.json` | `develop`: block delete, block force-push. |
| `04-protect-releases.json` | `release/v*`: block delete, block force-push. |

These four files do not require PR reviews. The rulesets that are actually
applied on the repo do: `main` and `develop` require at least one approving
review plus a code-owner review, and their payloads are maintained outside this
directory with their own runbook. So `02`–`04` staying review-free describes
these files only — do not read it as the repo's merge policy.

## Update a ruleset

List existing rulesets:

```
gh api repos/digithings-ai/digithings/rulesets --jq '.[] | {id, name}'
```

Update by ID:

```
gh api -X PUT repos/digithings-ai/digithings/rulesets/<ID> --input scripts/github-rulesets/<file>.json
```
