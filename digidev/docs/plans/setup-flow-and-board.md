# Setup flow and progress board implementation plan

Goal: implement the accepted review scope: adaptive setup entry, less repetitive questions, revision-aware orchestration state and an HTML board with text fallback.
Spec: ../design/setup-session-review.md. Existing profile states remain readable; approvals remain native cards and apply/undo.
Architecture: pure profile transitions and a separate pure run-state/renderer module. CLI prints proposed state or presentation; persistence uses existing apply answer records. No external dependencies, servers or global configuration edits.

- [x] Profile flow: offer explicit entry-depth selection for default starts; retain explicit --mode and existing states. Add optional description-driven proposals with rationale and uncertainty, user acceptance distinct from inference. Enable mode switching, section-level acceptance and accepting all remaining recommendations. Test old-state compatibility, inferred authority, explicit override preservation, conditional branches and Quick/Guided/Detailed.
- [x] Run state and board: stable task IDs, plan revision, owner, dependencies, evidence, next action, blockers and resume target. Validate states; mark dependent results stale on revision changes. HTML/text project the same state, escape untrusted content, use accessible expandable details and no approval actions. Test dependency/revision behavior, verification evidence and HTML escaping.
- [x] CLI and persistence: profile mode/propose/accept-section, run start/update/revise/render under existing profile command. Input/output JSON except --format html/text presentation. Validate run_state answer via existing apply flow. Test real CLI read-only behavior and apply/undo persistence.
- [x] Update PLAYBOOK and objectives: ownership/workspace architecture before drafts, optional cleanup lane, cross-plan review before pilot, cards only for material decisions, incremental render checks, exact approval bytes, evidence handbacks and blocker handoff. HTML via host preview/render where supported, text otherwise.
- [x] Run release-kit suite, fresh review and focused acceptance checks; commit. Notify the existing test session without restarting or changing its accepted profile.

Review focus: existing interviews must not restart; accepting defaults must not infer permissions; stale child results must not count as verified; HTML must not execute task text; displayed status must match saved state.

Validation: release-kit suite 602 passed; after board display polish, runboard/CLI 21 passed. Fresh review blockers fixed with failing-first regressions. Existing acceptance-state compatibility checked.
