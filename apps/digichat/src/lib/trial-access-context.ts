"use client";

import { createContext } from "react";
import type { TrialSendFailure } from "./trial-send-failure";

/** What the trial landing hands the chat: the access token and a failure sink. */
export type TrialAccess = {
  token?: string;
  onUnavailable?: (reason: TrialSendFailure) => void;
};

export const TrialAccessContext = createContext<TrialAccess>({});
