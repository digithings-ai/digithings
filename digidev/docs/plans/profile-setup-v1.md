# Profile setup implementation plan

Goal: ship a testable profile interview in the release kit, then restart detailed acceptance in the existing setup session.
Architecture: versioned catalogue + pure profile operations; existing answer/apply store persists structured profile JSON as a string. Cards and freeform interpretation remain agent-led, backed by CLI next-question and rendering output. No additional dependencies.
Spec: ../design/digidev-profile-setup-v1.md and ../design/digidev-profile-catalogue-v1.md.

Constraints: preserve consent/undo, no secret values, no inferred authority, no implicit provider switches. Keep existing commands compatible. Unused profile options never enter installed instructions.

Review focus: quick setup defaults; conditional/resumed answers; unsupported routing; conflicting freeform answers; preservation of explicit overrides.

- [x] Build catalogue and pure profile engine in lib/profiles.py and profiles/catalogue.json. Test first: quick/guided/detailed traversal, overrides, conditional branches, deterministic rendering, malformed state.
- [x] Integrate read-only `profile` CLI: catalogue, start, next, answer, render. Input/output JSON; persistence only by existing apply answer actions. Test real CLI roundtrip and malformed input.
- [x] Wire PLAYBOOK and profiles interview objective, Found/Fix/model guidance; explain private routing records and template/custom/freeform validation. Test documentation contracts.
- [x] Run release-kit suite, review actual diff, resolve findings. Keep version at current beta unless release policy requires increment.
- [ ] Inform existing acceptance thread with verified paths, commands, and detailed interview brief. Do not apply user instructions there automatically.

Verification: release-kit suite 556 passed before final bridge correction; final engine/CLI checks 30 passed after correction. Fresh review findings addressed. Acceptance-session handoff follows verification.
