# Objective: models

**Goal:** the developer can say in one sentence how a task gets its model and effort, while portable
instructions use roles and tiers. Preserve explicit preferences in a private routing record. The kit teaches the judgement. The developer's own tooling holds the settings.

## First principles

1. Route by difficulty, not by brand. Before choosing, name what goes wrong if the answer is wrong, and
   how anyone would find out.
2. When a cheap check exists (a test, a type check, a diff a human reads), use the lowest tier that
   passes it. The check catches the miss. This covers search, summary and mechanical edits under test.
3. When a mistake is expensive or no check exists, use the strongest tier and more effort. This covers
   a plan others build on, a security call, a migration and a review verdict.
4. Spend effort where reasoning compounds: planning and review, not typing. When the failure is a
   missed step, raise effort first. When the failure is a wrong idea, change the tier.
5. The reviewer is not the author's twin, where that can be helped. Prefer a different model, a
   different harness and a fresh context when available; a reviewer on the author's model shares
   its blind spots. Scale independence to risk: critical or high-risk changes get the strongest
   independent review available, and a simple change can get a short verification pass in the same
   context. This is a preference, not a gate. Most setups have one provider, so never block on a
   family or provider that is unavailable: use the best available reviewer and record which one.
6. Escalate on evidence. Two failed attempts at one tier is the signal to move up, not a third try.
7. Wide reading goes to a read-only scout at a low tier, which returns conclusions, not files.
8. A tier is resolved at run time by the harness. Validate private preferred models and supported
   effort against live availability; unsupported settings stay pending rather than silently changing.
9. Digidev setup itself follows the same routing: scouts wide-read/low; drafts throughput; advisors
   and review judgement/strongest available. Query harness usage before a parallel wave (PLAYBOOK
   budget gate). Do not max the top tier on every child.

## Evidence

- `digidev audit REPO`: every model reference in every instruction file, either a `model:` key or an
  id in prose, with its line number.
- `digidev verify REPO`: the `pins` probe.
- The seats the hub already names, each with a capability tier: `judgement`, `throughput` or
  `wide-read`.

## Ask

Use the Profiles routing tree for each role: tier, optional provider/model, effort, escalation,
concurrency, usage limits, approved fallback, and visibility. Preserve explicit user overrides.

- Which tier does each seat get? Default: the tiers the repo's seats page already names.
- Who decides effort for a task? Default: the session that dispatches it, by principle 3.
- Keep a pin the audit found? Default: no. Remove it from the repo, and the developer sets the
  equivalent in their own harness settings.

## May write

Portable edits through the existing consented plan: a pinned id in a kept file becomes its tier, or
`inherit`. A repo gets no models page, because the seat tiers already carry the routing.
Accepted private preferences live in profile state and its routing output; never in a shared hub.
An adapter must consume that record to claim it is applied; otherwise disclose the capability gap.

## Refuses

- Writing volatile model ids or effort settings into portable repository instructions.
- Recommending a specific model from memory. A comparison names its source and the date it was read.
- Editing the developer's harness settings. Print the change for them to make.
- Treating high effort as equivalent across providers, or automatically switching provider/account.

## Consent

Each pin removal is a `write` line in the dry-run diffstat, alongside the tier it becomes.

## Done when

- `digidev audit REPO` reports no model reference in any kept file, and `digidev verify REPO` exits 0.
- The run report records the developer's routing rule in their own words, in one sentence.
