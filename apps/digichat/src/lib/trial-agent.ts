/**
 * Per-trial Foundry routing (DigiChat 2.7.1).
 *
 * One shared container serves many trials. The URL path carries a trial id
 * (`/t/<trialId>`) and the deployment's `agentNameTemplate` is rendered into
 * the Foundry agent name — `trial-{trialId}` with id `abc…` becomes
 * `trial-abc…`. Everything fails closed: an id that is not 32 lowercase hex
 * characters, or a backend without a template, is refused; nothing ever falls
 * back to another deployment or agent.
 */

/** A trial id is 32 lowercase hex characters and nothing else. */
export const TRIAL_ID_PATTERN = /^[0-9a-f]{32}$/;

/** The one placeholder an `agentNameTemplate` must contain. */
export const TRIAL_ID_PLACEHOLDER = "{trialId}";

/** The plain-text body of a refused trial (404), shared by page and chat POST. */
export const TRIAL_NOT_FOUND_TEXT = "trial not found";

export function isTrialId(value: unknown): value is string {
  return typeof value === "string" && TRIAL_ID_PATTERN.test(value);
}

/**
 * Render the Foundry agent name for one trial. `template` has already been
 * validated to contain `{trialId}` and the caller has validated `trialId`.
 */
export function renderTrialAgentName(template: string, trialId: string): string {
  return template.split(TRIAL_ID_PLACEHOLDER).join(trialId);
}

/**
 * Why a Foundry backend's agent selection is invalid, or null when it is
 * valid. Exactly one of `agentName` / `agentNameTemplate` must be set; a
 * template must carry the literal `{trialId}` and may not ship a `REPLACE-`
 * placeholder. Mirrors the deployment schema and the env registry validator.
 */
export function foundryAgentSelectionIssue(backend: {
  agentName?: unknown;
  agentNameTemplate?: unknown;
}): string | null {
  const name = typeof backend.agentName === "string" ? backend.agentName.trim() : "";
  const template =
    typeof backend.agentNameTemplate === "string" ? backend.agentNameTemplate.trim() : "";
  if (name && template) {
    return 'foundry backend sets both "agentName" and "agentNameTemplate"; set exactly one';
  }
  if (!name && !template) {
    return 'foundry backend requires exactly one of "agentName" or "agentNameTemplate"';
  }
  if (template) {
    if (!template.includes(TRIAL_ID_PLACEHOLDER)) {
      return `foundry backend.agentNameTemplate must contain the literal "${TRIAL_ID_PLACEHOLDER}"`;
    }
    if (template.includes("REPLACE-")) {
      return "foundry backend.agentNameTemplate still holds a REPLACE- placeholder — render the config before deploying";
    }
  }
  return null;
}
