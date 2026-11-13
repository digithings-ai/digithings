# Digidev profile catalogue — v1 draft

Companion to [the design](digidev-profile-setup-v1.md). This is a versioned design artifact, not a runtime configuration. Remaining child branches must receive the same contract during implementation planning.

## Starter values

All values are proposed defaults pending user acceptance. Existing constraints and explicit answers take precedence. No starter supplies delivery or spending authorization.

| Section | project_orchestrator | parallel_tasks | hands_on |
|---|---|---|---|
| sessions | persistent_orchestrator | task_threads | single_agent |
| delegation | broad | selective | on_request |
| routing | premium_coordinator_economical_workers | balanced | balanced |
| autonomy | execute_within_scope | execute_within_scope | milestones |
| planning | milestones | lightweight | lightweight |
| communication | action_cards | brief | brief |
| decisions | recommend | recommend | discuss |
| implementation | follow_conventions | follow_conventions | follow_conventions |
| structure | keep_current | keep_current | keep_current |
| git | propose_pr_workflow | propose_pr_workflow | prepare_diff |
| verification | proportionate | proportionate | proportionate |
| review | substantive_changes | substantive_changes | risk_based |
| delivery | propose_ready_pr | propose_ready_pr | reviewable_diff |
| secrets | retain_existing_or_unresolved | retain_existing_or_unresolved | retain_existing_or_unresolved |
| tools | existing_only | existing_only | existing_only |
| continuity | project_notes | task_handoffs | minimal |
| recovery | adaptive | adaptive | ask_early |
| goals, personal | unresolved | unresolved | unresolved |

Model tier defaults for `premium_coordinator_economical_workers`: orchestrator strongest practical, moderate supported effort; scout and implementer economical capable, adaptive effort; planner/advisor strongest practical, adaptive effort; reviewer strongest practical for substantive/consequential changes; mechanical/test runner lowest capable. Concurrency adaptive within observed limits. Concrete provider/model remains unspecified until chosen. No fallback provider is implicitly authorized.

`balanced`: adaptive role tiers, economical mechanical work, stronger reasoning for consequential decisions. Effort adaptive; concrete model/provider unspecified. Missing capabilities and permissions remain unresolved in both templates.

## Complete branch: implementation-worker tier

Branch version: 1. Section: routing. Applicable when implementation delegation is enabled and the harness can delegate. Otherwise retain as inactive preference and disclose unsupported behavior. In Quick mode this branch is collapsed unless a material conflict exists; Guided offers Customize; Detailed exposes all applicable nodes.

| Stable question ID | Prompt | Stable values | Condition / next |
|---|---|---|---|
| routing.worker.tier | What should implementation workers normally use? | economical_capable / balanced / strongest_practical | Always in this active branch; recommend from accepted starter and task risks |
| routing.worker.model_mode | Do you want to name a preferred model? | runtime_selection / explicit_preference | Customization; explicit_preference opens provider and model fields |
| routing.worker.provider | Which provider should supply the worker? | Provider ID from live catalogue | explicit_preference; unavailable requested provider recorded as unresolved, never replaced silently |
| routing.worker.model | Which available model do you prefer? | Model ID scoped to selected provider | explicit_preference; accept free-text unavailable preference as unresolved; model change rechecks effort |
| routing.worker.effort | How should worker effort be selected? | adaptive / supported_explicit | Always; supported_explicit opens an effort setting supplied by the selected provider; without a known model use adaptive or defer |
| routing.worker.effort_value | Which supported effort setting do you prefer? | Exact live supported value | supported_explicit and known model; unsupported values remain unresolved |
| routing.worker.escalation | When should the orchestrator reconsider routing? | evidence_driven / ask_before_change / custom_conditions | Always; evidence_driven recommends reconsidering after repeated failed attempts or consequential uncertainty; a stronger route must remain within authorized resources |
| routing.worker.escalation_conditions | Describe your escalation triggers. | Free text normalized to proposed structured triggers | custom_conditions; confirm interpretation before activation |
| routing.worker.fallback | What if the preferred worker is unavailable? | ask / approved_order / pause | Always; approved_order opens explicit ordered provider/model selections and checks cost/data-handling boundaries |
| routing.worker.fallback_order | Which alternatives may be used, in order? | Ordered live catalogue references | approved_order; an empty list is invalid; choices authorize routing only within separately established account/spending scope |
| routing.worker.confirm | Does this worker policy match your intent? | accept / revise / describe | Show resolved behavior and missing capabilities; describe produces proposed corrections |

Every displayed card labels its context-derived recommendation. Option IDs stay stable even if displayed labels change. Free text does not have to match an enum; preserve it as a proposal until validated. Standard branch controls: accept remaining recommendations, keep existing values, leave unspecified, back, and resume later.

## Emitted fragments and storage

| Fragment ID | Trigger | Portable instruction meaning |
|---|---|---|
| routing.worker.tier.v1 | Resolved accepted tier | Dispatch implementation to the selected capability tier, resolved at runtime. |
| routing.worker.effort.v1 | Accepted adaptive or explicit effort policy | Select effort according to the accepted role policy and actual model support. Exact provider settings stay in the private routing record. |
| routing.worker.escalation.v1 | Accepted escalation policy | Reconsider routing on the chosen evidence; apply approved stronger routing or surface the decision. |
| routing.worker.fallback.v1 | Accepted fallback policy | Use the approved fallback policy; disclose unavailable capability and unresolved choices. |

Concrete provider/model IDs, exact effort values, approved fallback order, timestamps, and catalogue snapshot references belong in the private routing record. Portable fragments reference the policy; adapters must actually supply that record at dispatch. An adapter that cannot consume it reports the limitation instead of claiming the preference is applied.

Validation: model belongs to provider; explicit effort is supported; fallback order has no duplicates; accepted values have provenance; no unresolved model is presented as executable; no fallback expands authorization. An unsupported capability can be deferred without blocking unrelated sections. If the user requires it, affected activation remains pending.

Example: user explicitly requests economical workers with strong effort. Record tier as explicit, effort as proposed until a provider/model is known. If that model lacks effort control, show Use supported defaults / Choose another available model / Leave this pending. Never equate another provider's high setting with a known amount of reasoning.

## Remaining catalogue work

Before executable implementation, instantiate all remaining child questions with stable IDs, values, conditions, validation, emitted fragments, and conflict rules. Review whether a child needs a separate question or is better represented by one freeform field. Keep this reference out of always-loaded repository instructions.
