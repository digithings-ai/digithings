# Digidev setup session review

Reviewed 13 November 2026. Scope: all 522 timeline items in the existing acceptance session, including question inputs, command results, steering messages, delegation briefs and reported results. Child threads were not independently audited. This reviews the historical run through item 521, not any subsequent progress. Item numbers below are timeline positions, not line numbers.

Source: <t3-thread://v2/05c80429-94d4-4674-8139-0a7803475bf9/mcp:launch:2c24dd720e3260ac3e26a083b64b798f4a142b363f79da2df6bb437ca074b615>

## Assessment

The session uncovered useful facts, protected unpublished work, adapted to corrections, and disclosed failing verification. It also took too long to establish the desired setup, repeatedly exposed internal sequencing decisions, and treated a progress transcript as its plan. Improve the entry flow and state model before polishing presentation alone.

This was a moving-target acceptance run: the kit changed during the session. The first run predates profiles. The parent explicitly injected Detailed mode at item 335, so bypassing the mode choice was partly our handoff's fault. The product still needs an explicit entry-depth choice for new runs; existing users can change depth without restarting.

## 1. Survey and Paperclip rescue — items 0–108

Observed: survey identified 70 checkouts; the user requested consolidation. The main thread then did extensive git rescue work, hit shell/ref-list errors, and discovered shallow/partial clone issues iteratively. At item 72 the user asked why it had taken about 20 minutes. The session later required repeated steering into orchestration.

Keep: identify the running checkout, preserve unique commits, verify bundles, show effects before archive.

Change: separate instruction setup from optional environment repair. A lightweight initial survey should establish ownership, scope and setup obstacles. Delegate repair with a bounded brief; continue independent preference work while repair runs. If repair would dominate setup, offer Complete instructions first / Include cleanup / Defer cleanup. The user did authorize cleanup here; the failure was losing the setup's critical path, not doing unauthorized cleanup.

## 2. Cleanup orchestration — items 109–208

Observed: orchestration/board steering at 109 and 113; useful rescue subagent result at 122. Repeated cards asked what to do next (131, 143, 150, 161), alongside legitimate archive-consent cards. A subscription limit interrupted at 166. Board rows sometimes said Survey complete while its required facts remained pending (136, 148).

Change: the orchestrator chooses reversible operational sequencing within scope. Reserve cards for preferences, material tradeoffs and concrete consent. Track each work item with a stable ID, owner, dependency, evidence, next action and status. Distinguish deferred cleanup from incomplete required setup. Query usage before a heavy wave when the harness supports it; unknown quota is explicitly unknown. Do not label the entire historical run a failure against a 30-minute rule introduced later.

## 3. Parallel planning and pilot — items 209–290

Observed: two planners were launched in parallel at 215/217; drafts covered 22 repos before ownership and landing preferences were fully settled. The pilot was applied before the machine advisor's cross-cutting findings arrived. Later findings included missing gate targets, identity guidance and colliding writes (239, 285). The session initially captured tail's exit status rather than verify's and corrected itself (253).

Change: validate workspace architecture, included/excluded repos, tracked-file policy and review policy before per-repo generation. Exploration can run concurrently; mutation waits for shared-design review and plan-composition checks. Detect overlapping paths across all plans. Review a representative complete pilot before rollout. Required checks must record the actual command's exit status.

Routing: some broad exploration used premium/high-effort planners; later low-effort scouts were better matched. Distinguish fact collection from architectural judgment. Without usage/cost records, actual savings cannot be quantified.

## 4. Scope and workspace redesign — items 291–334

Observed: user excluded client repos and clarified ownership at 291, then described a workspace-first layer at 326. Existing repo-oriented drafts were replaced by local overlay and workspace designs. The session cancelled superseded designers, but old-layout tester/scout work remained visible as running after its relevance changed (321, 501).

Change: ask early who owns each repo, where shared instructions live, whether tracked files may change, and whether configuration is personal or shared with contributors. Existing folders are not implicit maintenance scope. Version the accepted plan; when scope changes, list which tasks/results are reusable, stale or cancelled. Bind verification to the installed revision/layout, never a superseded pilot.

## 5. Profile interview — items 335–484

Observed: the parent requested Detailed, not an entry-mode card (335). Freeform started at 347; selecting “I'll describe it” produced no text, requiring a separate message (349). User description at 355 was rich enough to infer many later choices. There were 93 question prompts across 25 request events from the profile entry onward, including final save/repair cards. This is not 209 distinct interview answers: branches were bundled, skipped or filled by recommendation. User explicitly requested remaining recommendations at 471.

Question improvements:

- Give three clear entry paths: Use a recommended setup / Review section profiles / Answer detailed questions. Offer Describe my workflow before or alongside this choice. Allow accepting recommendations at any point.
- Show the proposed full configuration and named exceptions before accepting defaults. “Recommended” must describe an actual versioned set, not an undefined instruction to guess later.
- Infer tentative choices from freeform, label the basis, then ask only about uncertainty, contradictions or consequential omissions. Unusual workspaces can justify recommending deeper review of particular sections; uniqueness alone should not force all questions.
- Detailed mode exposes every applicable question, including dynamic role/model branches, with explicit section skip. The catalogue count is informational, never a completion target. Currently the catalogue has 210 nodes after the handback addition.
- Replace vague questions such as “ordinary or sensitive?” and “task owner or orchestrator?” with concrete consequences and plain-language roles.
- Avoid false choices such as project versus client, and preserve multiple selections. This storage defect is already fixed.
- One coherent decision per card. Small batches are appropriate only for independent related preferences; do not mix unrelated sections or ask acceptance of a scenario whose settings are being chosen in the same batch.
- Present section profile first, then optional details. Do not ask four questions merely because the tool supports four.
- Use section scenario checks where ambiguity or risk warrants them, plus one final end-to-end playback. Reconfirming each obvious section adds little.
- Scope statements must remain scoped. Explicit source-control exceptions should survive templates. Treat preferences, authorization and enforced controls separately.
- Freeform capture should use a direct invitation to speak/type with a clear continue path. A button labeled “I'll describe it” is a navigation action, not a completed answer.

Card contract: topic and human-readable progress; one concrete decision; recommendation and one-sentence reason; material consequence; alternatives; Customize / Accept remaining recommendations when applicable. Internal IDs stay in state, not question wording. A card requesting action names precisely what it authorizes.

## 6. Render defects, saved state and resumption — items 482–521

Observed: generated output dropped custom rules, emitted raw values and an unspecified rule. The session correctly disclosed these and held installation. Profile defects are now fixed in 71129f1955; do not count them as current unresolved implementation bugs. The latest session report confirms corrected rendering, with workspace plans being regenerated and installation verification still pending.

Change: validate representative rendered output before a long interview, then render incrementally after each confirmed section. Test the full interview → generated files → fresh-reader path, including custom statements and exceptions. Unit-test counts do not prove the setup is usable.

The defect handoff was not closed automatically: the session waited, and the user had to ask the kit thread to check it. Track blocker owner, reproduction, blocking tasks, fix revision and resume target. Deliver a verified fix to the waiting session without requiring the user to relay it.

At 480 the user saw a save dry-run; after the combined playback/save approval, 485 inserted playback acceptance, reran dry-run and applied. The new state had changed after the displayed preview. The change was narrow and disclosed at 488, but the exact-preview contract should not depend on such exceptions. Separate configuration acceptance from exact file-write approval, then preview and apply the same final bytes.

## Proposed opening flow

1. Lightweight survey plus optional freeform description. Avoid reading secrets or deep-diving every repo.
2. Proposed setup summary: working style, workspace architecture, scope, routing, source control, review and exceptions. Show what was explicit versus inferred.
3. Mode card: Use recommended setup / Review sections / Full detail. Recommendation is based on uncertainty and consequences, with a brief reason. Respect a pre-existing explicit mode choice, but keep the ability to change it visible.
4. Quick path: confirm proposed defaults and exceptions; only unresolved material choices interrupt. Section path: accept/customize each section. Detail path: all applicable children, with skip and accept-remaining controls.
5. Plan review, short pilot, exact approval, install, real harness-loading checks, rollback check and evidence-backed completion. Optional cleanup remains a separate lane.

For this historical workspace I recommend section review, with deeper questions on client boundaries, local-only overlays, shared instruction loading and release permissions. Your description already answers many communication/delegation questions. Full detail remains selectable and can be recommended when substantial uncertainty spans most sections.

## Progress and HTML presentation

Use an HTML view generated from the same structured run state used for CLI/text and resumption. Store facts once; presentation is a projection. The view is a timestamped snapshot unless the host explicitly supports updating it. Do not imply that an old rendered board updates itself.

Always visible: current phase, current activity, whether input is needed, next expected result, blockers, and a concise stage list. Expand for task owners, evidence, affected repos, dry-run details and deferred work. Use honest statuses: proposed, running, awaiting input, blocked, applied, verified, deferred, stale, cancelled. “Applied” never appears as “finished.” Avoid a completion percentage when scope/denominator is changing.

Keep action approval in the harness's native question cards. HTML supports reading and exploring; it does not silently create a second approval system. Provide concise plain-text fallback for harnesses without HTML. Emit updated boards on meaningful transitions, not on every tool call or repeated unchanged turn.

Task record: stable ID; plan revision; scope; owner/delegate reference; dependencies; status; expected output; evidence; next action; blocker/fix owner. Recommendation record: question ID; suggested value; source; rationale; uncertainty; user acceptance. These are separate from permissions.

## Recommended change order

1. Entry-mode choice and description-driven recommendations, with accept-remaining controls.
2. Correct sequencing: ownership/workspace architecture before drafts; reviewed pilot before rollout.
3. Stable run/plan state and revision-aware delegation/verification; automatic blocker handoff.
4. Clearer cards, multi-selection and conditional questioning; fewer redundant confirmations.
5. HTML board derived from that state, plus plain-text fallback.
6. Full acceptance tests across Quick, Section and Detailed modes, including interruptions and custom exceptions.

Implementation should prove: Quick reaches preview without individual questions beyond genuine gaps; Section expands only chosen sections; Detailed offers all applicable nodes; accepted custom intent survives generated files; changed plans invalidate only dependent results; approval applies exact shown bytes; each blocked task has an owner and resume event; the HTML and text views agree with persisted state.

No product instructions or active setup tasks were changed by this review. The companion HTML is a proposed interaction design and a historical status snapshot, not live control of the acceptance session.
