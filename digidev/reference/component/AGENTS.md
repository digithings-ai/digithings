<!-- EXAMPLE — a component's extra rules. Copy to <repo>/<component>/AGENTS.md; it inherits the root hub. -->
# AGENTS.md — {{COMPONENT}}

Read the repository `AGENTS.md` first: it holds the rules that apply everywhere, and this file only
adds what is specific to this directory. If the two disagree, the root wins and this file is wrong.

- Test this component: `{{COMPONENT_TEST_CMD}}`. Everything else: the root hub.
- Change files under `{{COMPONENT}}/` unless the work genuinely needs more. A change crossing
  components is a `judgement` seat task: say why first, because the blast radius is no longer local.
- Do not hand-edit generated files here; regenerate them.
- No dependency for this component without asking.
