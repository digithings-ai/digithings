/**
 * Header carrying the trial access token on chat and agent-surface requests.
 * `Authorization` is reserved for machine keys, so the trial token never
 * rides on it here (the readiness route alone takes it as a Bearer token).
 */
export const TRIAL_TOKEN_HEADER = "x-trial-access-token";
