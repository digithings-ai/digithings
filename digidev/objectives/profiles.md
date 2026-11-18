# Objective: profiles

**Goal:** accepted preferences become compact instructions, through a resumable question tree.
The catalogue is setup material; only selected behavior belongs in installed instructions.

## Evidence

- `digidev survey ROOT`, `digidev audit REPO`, existing answers, and live harness capabilities.
- `digidev profile catalogue` supplies stable IDs, templates, branches, and applicable choices.
- Existing instructions are evidence, not proof of preference. Record provenance for every answer:
  explicit, template, existing, or inferred; preserve scope and unresolved conflicts.

## Ask

- Interview depth: Quick, Guided, Detailed, or adjust existing setup? Default: recommend from evidence and uncertainty; honor an
  explicitly requested Detailed acceptance run without asking the depth again.
- Describe your ideal workflow end to end, by voice or text? Default: optional freeform first.
- Starter: project orchestrator, parallel task runner, or hands-on collaborator? Default: recommend
  from the description and survey, explain why once, and preserve explicit overrides.
- Section choice: recommendation, customize, describe, keep existing, or unspecified? Default:
  recommend from accepted preferences; unsupported choices stay visibly pending.
- Does the scenario match your intent, or what should change? Default: propose a normal task and
  one relevant exception, then confirm corrections on a card.

Offer the mode choice at entry, after an optional description and proposed full setup.
Quick accepts the proposed defaults and exceptions together; show only material gaps and validation.
Guided visits section profiles; Detailed expands every applicable child, with per-section skip.
Recommend deeper sections for consequential uncertainty; uniqueness alone never forces full detail.
Use `profile propose STATE --proposals JSON` for sourced candidate answers; explicit choices win.
`profile set-mode STATE --mode MODE` switches depth; `accept-section STATE --section ID` accepts
remaining section recommendations. Validate inferred summaries before activation.
Use cards with a recommended choice. “Skip” explicitly means use recommendation, keep existing,
or leave unspecified. Leave unspecified emits no new rule. Silence never confirms an answer.

For each freeform answer, extract proposed instruction summaries; keep raw transcripts and supporting excerpts private.
Store only the proposed instruction summary in the description field. A section acceptance confirms
that summary for rendering; unconfirmed text stays out. Optional description cards accept
`{"skip": true}` to skip. Use `profile accept-recommendations STATE` for bulk defaults with
recommended provenance; it preserves explicit answers and still requires final scenario confirmation. Separate
examples, aspirations, negation, and inferred intent from explicit requirements. Validate before
activation; an inference never creates authorization to spend, publish, merge, or access credentials.

## May write

CLI profile commands print JSON. `next`, `answer` and `render` do not write. An explicit `profile start`
shows the dry-run diffstat on stderr, then stores `profile_setup`. A rerun honors `--mode`; a new choice
needs `--force`, which rebuilds template-origin answers and keeps explicit ones. `local_dashboard` shares
`project_orchestrator` values; its id records choice b. Use `profile start`, `next STATE` and
`answer STATE --question ID --value JSON` to propose, continue and update a state.
Persist that state as a JSON string in an `answer` named `profile_setup`, with a repo scope where needed.
Keep secrets and sensitive transcripts out of state. Resume accepted answers rather than repeating the interview.
Parent changes deactivate incompatible children; explicit compatible overrides survive template changes.

`digidev profile render STATE` proposes active instructions and a private routing record. Integrate
selected fragments into the correct owned files through Found/Fix, preserving limits and pointers.
Render before the dry run; apply the exact approved bytes. No automatic repository restructuring,
harness-setting edits, or new enforced gates comes from choosing a profile.

## Refuses

- Treating a template, inference, preselected choice, or silence as permission.
- Emitting unselected questions, private excerpts, or volatile model settings into portable hubs.
- Substituting unavailable providers, models, or unsupported effort without an approved fallback.
- Turning every preference into a hard gate. Explain a concrete failure before proposing enforcement.
- Silently resolving contradictory explicit answers. Ask narrowly; continue unrelated sections.

## Consent

Profile selection confirms preferences; filesystem changes still require the existing dry-run
and apply consent. Preview sources, inherited defaults, unresolved choices, and capability gaps.
Offer concrete pushback: repeated review of trivial edits adds delay; stronger worker effort can
cost more than a better model; repository moves deserve their own scoped plan.

## Done when

- `digidev profile next STATE` shows no unexplained applicable unanswered choice for the chosen depth.
- A normal-task and relevant exception scenario match accepted preferences; avoid redundant checks.
- `digidev profile render STATE` includes only resolved active behavior, with provenance and gaps.
- Accepted state is recorded through apply; Found/Fix and `digidev verify REPO` still finish the install.
