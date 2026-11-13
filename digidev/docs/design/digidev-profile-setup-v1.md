# Digidev profile setup — design v1

Status: proposed design, 2026-11-13. This document defines a setup interview and its output contract. It does not change installed instructions or grant permissions.

## Intent and approach

Let developers describe their workflow, select reusable profiles, and customize individual behaviors through question cards. Recommend choices from observed project facts and stated preferences. Keep unused options out of generated instructions.

Chosen approach: composable section profiles with conditional question trees. A single large preset couples unrelated decisions; a flat exhaustive questionnaire makes quick setup expensive. Starter presets initialize independent sections, which remain editable.

Success means quick setup requires no branch expansion; detailed setup can override each behavior; users can correct inferred preferences; saved answers resume without repetition; generated instructions reflect only resolved active selections.

## Interview flow

1. Survey existing instructions, repositories, harness capabilities, tools, and available usage. Label unavailable facts unknown. Existing configuration is evidence, not automatic user preference.
2. Ask interview depth: Quick / Guided / Detailed / Adjust existing setup. Depth controls questions shown, not available capabilities. Show remaining sections rather than promise a fixed duration for exhaustive interviews.
3. Invite an optional spoken or typed description of a normal task from request to completion. Support text when transcription is unavailable. Extract tentative preferences with source excerpts; distinguish explicit, inferred, and unresolved statements.
4. Recommend a starter and explain why in one sentence. Offer Project orchestrator / Parallel task runner / Hands-on collaborator / Custom. Apply a starter as proposed answers, without erasing explicit choices.
5. Quick accepts the starter’s section defaults together and shows only conflicts, missing required facts, and validation scenarios. Guided walks section cards; Detailed expands applicable questions. Walk relevant sections in the selected mode. Each offers Use recommendation / Customize / Describe in my own words / Keep existing / Leave unspecified. Harness option limits may require a follow-up card. Free text remains available.
6. Expand only requested or conflict-relevant branches. Users may accept the remaining section defaults at any depth. Detailed mode still skips inapplicable branches.
7. Validate with concrete scenarios and a short behavior playback. Resolve material conflicts with a narrow card; show proposed corrections before adopting inferred rules.
8. Render proposed files without changing installed files. Preview selected behavior, exact instruction diffs, capability gaps, and unresolved settings. Use the existing dry-run/apply consent flow, then apply the exact approved bytes; changed inputs require a new preview.
9. Verify generated instructions and record limitations. Save progress after each answer so resumption preserves compatible choices.

Changing a parent deactivates incompatible children but retains their history. Returning to that branch offers restoration after checking compatibility. A changed template version never silently changes an accepted answer.

## Section catalogue

Each row defines a major question, template choices, and optional child questions. Defaults are contextual recommendations, never implicit authorization.

| ID / major question | Section templates | Optional child questions |
|---|---|---|
| goals: What work should this setup support? | Product / Client work / Maintenance / Learning | Typical task size? Consequences of failure? Deadlines? What counts as finished? Which projects require separation? |
| sessions: How should sessions own work? | Persistent orchestrator / Task threads / Single agent | One session per project or client? May it create threads? When should it hand off? Can it implement small changes itself? |
| delegation: What should be delegated? | Broad / Selective / On request | Which roles? Maximum concurrency? Read-only scouts? Who owns overlapping paths? Who integrates results? When cancel stalled children? |
| routing: How should models be selected? | Economy / Balanced / Premium / Role matrix | See routing subtree below. |
| autonomy: When should agents ask? | Execute within scope / Milestone checks / Plan first | Which assumptions may proceed? What changes scope? Dependencies? Architecture changes? External actions? Which existing approvals apply? |
| planning: How much preparation helps? | Lightweight / Milestones / Specification | Research threshold? Prototype first? Acceptance criteria? When update a plan? Who resolves uncertain requirements? |
| communication: What should the user see? | Action cards / Brief prose / Detailed | Update cadence? Blocker format? Technical depth? Language? Final report format? Evidence links? Accessibility needs? |
| decisions: How should choices be presented? | Recommend / Compare / Discuss | How many options? Explain tradeoffs? May reversible defaults proceed? Which answers block dependent work? |
| implementation: How should code evolve? | Follow conventions / Targeted cleanup / Modernize deliberately | Refactor boundaries? Dependencies? Compatibility? Generated files? Documentation expectations? |
| structure: How should repositories be organized? | Keep current / Recommend improvements / Explicit organization | Monorepo or separate? Shared packages? Client isolation? Names? Scratch and prototypes? Archive location? Propose migrations separately? |
| git: How should work move through source control? | Prepare diff / PR workflow / Authorized delivery | Branch base and naming? Worktrees? Commit size? Automatic commits? Draft PRs? Stacks? Conflict ownership? Merge strategy? |
| verification: How should correctness be checked? | Proportionate / Test first / Additional assurance | Existing checks? New tests by change type? Browser/device triggers? Flaky failures? Missing validation? When broaden checks? |
| review: How should review work? | Risk based / Substantive changes / Controlled release | Fresh context? Independent author? Different family preference? Specialist triggers? Blocking severity? Retry/cycle limit? Who adjudicates disagreements? |
| delivery: Where should agents stop? | Reviewable diff / Ready PR / Authorized release | Merge authority? Staging? Production? Release notes? Rollback? Monitoring? Cleanup? |
| secrets: How should access work? | Existing manager / Runtime injection / Local env workflow | Approved accounts and environments? Missing-access channel? Child access scope? Rotation owner? Redaction? Non-secret examples? |
| tools: How should tools be chosen? | Existing only / Recommend additions / Configure approved | Preferred tools? Installation scope? External services? Connector permissions? Portability? Provider restrictions? |
| continuity: What should persist? | Project notes / Task handoffs / Minimal | Decisions versus transcripts? Location? Freshness? Ownership? Client isolation? Retention? Compaction handoff? |
| recovery: What happens when work stalls? | Adaptive recovery / Ask early / Preserve for later | Retry budget? Model escalation? Re-scope? Preserve evidence? Revert own changes? Stop expensive loops? Resume record? |
| personal: What else should agents understand? | Existing preferences / Freeform | Ideal workflow? Repeated frustrations? Good/bad outputs? Exceptions? Anything the cards missed? |

## Routing subtree

First choose optimization: balanced value, lowest practical spend, fastest completion, or highest quality within an explicit resource boundary. Keep cost, subscription usage, latency, and confidence distinct.

For orchestrator, scout, implementer, planner/advisor, reviewer, and mechanical/test runner, independently ask:

- Preferred capability tier: economical capable / balanced / strongest practical.
- Optional preferred providers and concrete models, resolved against the live catalogue.
- Effort: adaptive or an explicitly supported provider setting. Different providers' labels are not equivalent.
- Conditions that justify stronger routing: consequential decisions, weak validation, ambiguity, repeated failures, or task complexity.
- Approved fallback order, including whether switching provider is permitted. If unavailable, disclose the gap and ask when no authorized fallback exists.

Additional branches: concurrency limits; subscription priority; premium allowance; budget warning behavior; refresh/wait preference; routing visibility; retry limits; escalation versus re-scope. Unknown quota remains unknown. Explicit spending/provider boundaries override optimization preferences.

User starter proposal: strongest practical persistent orchestrator at moderate supported effort; economical capable exploration and implementation workers; higher worker effort when useful; strong planning/advice for consequential work; proportionate checks and targeted independent review. Orchestrator integrates concise results rather than repeating every investigation.

Concrete model names mentioned in conversation are unverified examples, not catalogue facts. Preserve explicit model preferences in a private routing record or supported harness settings proposal. Portable repository instructions reference roles and tiers. Existing blanket model/effort bans must be revised deliberately before supporting this split; never silently discard user preferences or edit harness settings as part of profiling.

## Sample question cards

Session: “How should a project session work?” Recommended: Persistent orchestrator, because you described a long-running project desk. Alternatives: Task threads / Single agent. Follow-up: Use section template / Customize delegation / Describe more.

Worker routing: “What should implementation workers normally use?” Recommended: Economical capable tier with escalation. Alternatives: Balanced / Strongest practical. Custom branch: preferred provider/model → supported effort → approved fallback → escalation conditions.

Review: “When should independent review run?” Recommended: Substantive or consequential changes. Alternatives: Every change / Only specified risks. Custom branch: specialist triggers → blocking findings → disagreement handling → cycle limit.

Validation: “This is how a normal task would run: the orchestrator scopes it, an economical worker implements it, checks run, and significant changes receive independent review before the agreed delivery boundary.” Options: Matches my intent / Change a section / Describe what is wrong.

Every real card identifies its recommended option. Approval cards describe a concrete action; silence and a preselected answer never count as approval.

## Freeform interpretation and pushback

Store a short supporting excerpt for each extracted preference. Treat hypotheticals, examples, negations, and aspirations separately from explicit requirements. An inference cannot authorize spending, publication, credential access, or protected actions.

Validate at least a normal task and one relevant exception; offer additional scenarios in detailed mode: small tested fix, architectural migration, repeated worker failure, serious review finding near deadline, unavailable provider, and low or unknown usage.

Pushback states the concrete consequence and offers an adjustment:

- Three reviewers on every edit add cost and delay; recommend one substantive-change review plus specialists for identified risks.
- Cheap models at maximum effort can cost more or take longer; recommend observing validation and escalating when justified.
- Approval before every commit repeatedly interrupts work; offer approval at an appropriate delivery boundary.
- Desired repository restructuring can be recorded now while migrations receive their own scoped plan.

Classify each setting as preference, conditional policy, authorization boundary, or enforced control. Markdown expresses guidance; CI and tooling enforce controls. Recommend new hard gates only for a named failure and proportionate consequence. Profile preferences cannot override higher-priority rules or existing enforced boundaries.

## Versioned data and generation contract

The companion `digidev-profile-catalogue-v1.md` instantiates starter defaults and one complete branch. The remaining child definitions are an explicit implementation-planning deliverable; this design is not a complete executable catalogue. Catalogue v1 defines stable question/option IDs, parent conditions, applicability, recommendation inputs, validation, emitted fragment IDs, and conflicts. Starter/section templates reference these IDs and have independent versions.

Answer record: question ID, value, scope (personal/client/project/repo/task), origin (explicit/template/inferred/existing), supporting excerpt when relevant, confirmation state, template/catalogue version, and active/inactive state. Keep secrets out of answers and evidence. Freeform records may be sensitive; default to private local storage, minimize excerpts, and allow deletion.

Resolution: governing constraints first; explicit scoped overrides over inherited defaults; direct answers over inferred proposals. Conflicting explicit answers require resolution rather than a silent winner. Preview inherited values and their sources. Unspecified settings emit no new rule; existing instructions remain subject to conflict auditing.

The same resolved answers, catalogue versions, observed facts snapshot, and renderer version produce the same ordered fragments. Natural-language extraction and recommendation are advisory stages; freeze their accepted structured output before deterministic rendering. Revalidate changeable runtime capabilities at dispatch.

Compile only active behaviors. Deduplicate overlapping rules, reject contradictions, and keep volatile routing configuration separate. Preserve current hub/page size budgets; split conditional detail into linked pages and stop for revision rather than truncate instructions. Include a provenance map from generated rules to accepted answers, stored outside always-loaded instructions.

## Integration scope and acceptance checks

Extend the existing survey → answers → dry-run plan → apply → verify flow. Inspect actual answer validation, storage, rendering, and probes before implementation; current working-mode validation only accepts orchestrator/threads. Existing Found/Fix consent and ownership rules continue to apply until explicitly revised. Profiling itself changes no repository layout, secrets, provider subscriptions, or release permissions.

Acceptance checks:

1. Quick setup reaches preview without expanding any section.
2. Each applicable section can be customized independently; parent changes preserve compatible answers.
3. Freeform inferences appear as proposals and cannot grant authority.
4. Unavailable models and unsupported effort produce a disclosed gap, never a silent substitution.
5. Conflicting selections block only affected generation/actions; unrelated interview work continues.
6. Resume repeats no resolved questions; catalogue upgrades show changed defaults before adoption.
7. Unselected options and private excerpts never appear in generated repository instructions.
8. Identical frozen inputs produce identical fragments; current capability checks remain separate.
9. Size limits fail visibly; all emitted pointers resolve; selected behaviors survive a fresh-reader scenario check.
10. Existing-setup adjustment shows a diff and preserves unrelated owned configuration.

## Evidence and limits

AGENTS.md format and examples: https://agents.md/ . Actionable commands and conventions are useful candidates, with project facts verified locally.

Evaluating AGENTS.md, revised September 2026: https://arxiv.org/abs/2602.11988 . Its experiments found no general success improvement and increased inference costs; this supports evaluating generated instructions rather than assuming more text helps.

Anthropic context engineering: https://www.anthropic.com/research/effective-context-engineering-for-ai-agents . Supports selective context and progressive disclosure. These sources motivate compact output; the proposed profile taxonomy is our design, not a research-established optimum.

Next: approve/revise this design, then write the implementation plan. No product implementation is included in this deliverable.
