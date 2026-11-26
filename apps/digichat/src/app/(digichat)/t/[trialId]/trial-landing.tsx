"use client";

/**
 * `/t/{id}` trial landing. The link carries the access token in its URL
 * fragment (`#k=…`), which never reaches a server. This component moves it
 * into sessionStorage, strips it from the address bar, then asks the
 * same-origin readiness route (bearer token) what state the trial is in and
 * polls, bounded, until chat can open on this same URL. Polling is read-only:
 * it never provisions, creates an agent or sends email.
 */
import { useCallback, useEffect, useRef, useState } from "react";
import { p } from "@/lib/base-path";
import type { DigichatClientConfig } from "@/lib/deploy-config";
import {
  LANDING_COPY,
  MAX_CONSECUTIVE_FAILURES,
  POLL_BUDGET_MS,
  pollDelayMs,
  readFragmentToken,
  viewForState,
  type LandingView,
} from "@/lib/trial-landing";
import { isTrialReadinessState } from "@/lib/trial-readiness";
import { HomeStockClient } from "../../home-stock-client";
import "./trial-landing.css";

type Props = { clientConfig: DigichatClientConfig; trialId: string };

type Check = { kind: "view"; view: LandingView } | { kind: "failure" };

const storageKey = (trialId: string) => `digichat-trial-token:${trialId}`;

/** Fragment first (and strip it), then this tab's sessionStorage. */
function resolveToken(trialId: string): string | null {
  const key = storageKey(trialId);
  const fromHash = readFragmentToken(window.location.hash);
  if (fromHash) {
    try {
      window.sessionStorage.setItem(key, fromHash);
    } catch {
      // storage blocked: the token still works for this page load
    }
    window.history.replaceState(
      window.history.state,
      "",
      `${window.location.pathname}${window.location.search}`,
    );
    return fromHash;
  }
  try {
    return window.sessionStorage.getItem(key);
  } catch {
    return null;
  }
}

async function checkOnce(trialId: string, token: string, signal: AbortSignal): Promise<Check> {
  try {
    const res = await fetch(p(`/api/trial/${trialId}/chat-readiness`), {
      cache: "no-store",
      headers: { authorization: `Bearer ${token}` },
      signal,
    });
    if (res.status === 404) return { kind: "view", view: "unknown" };
    if (!res.ok) return { kind: "failure" };
    const body = (await res.json()) as { state?: unknown };
    if (!isTrialReadinessState(body.state)) return { kind: "failure" };
    return { kind: "view", view: viewForState(body.state) };
  } catch {
    return { kind: "failure" };
  }
}

const TERMINAL: readonly LandingView[] = ["failed", "expired", "unknown"];

export function TrialLanding({ clientConfig, trialId }: Props) {
  const [token, setToken] = useState<string | null | undefined>(undefined);
  const [polledView, setView] = useState<LandingView>("checking");
  // No token at all is the unknown state; derived, not stored.
  const view: LandingView = token === null ? "unknown" : polledView;
  const [lastChecked, setLastChecked] = useState<Date | null>(null);
  // Chat stays mounted once opened, so an in-place maintenance notice never
  // loses the conversation.
  const [chatOpen, setChatOpen] = useState(false);
  const [generation, setGeneration] = useState(0);
  const rootRef = useRef<HTMLElement | null>(null);
  const restoreFocusRef = useRef<Element | null>(null);

  useEffect(() => {
    // The fragment exists only in the browser, so it is read after mount.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    setToken(resolveToken(trialId));
  }, [trialId]);

  useEffect(() => {
    if (token === undefined) return;
    if (!token) return;
    const controller = new AbortController();
    const startedAt = Date.now();
    let timer: ReturnType<typeof setTimeout> | undefined;
    let failures = 0;
    let attempt = 0;

    const schedule = () => {
      const delay = pollDelayMs(attempt++);
      if (Date.now() - startedAt + delay > POLL_BUDGET_MS) {
        setView("retry");
        return;
      }
      timer = setTimeout(run, delay);
    };

    const run = async () => {
      const result = await checkOnce(trialId, token, controller.signal);
      if (controller.signal.aborted) return;
      setLastChecked(new Date());
      if (result.kind === "failure") {
        failures += 1;
        if (failures >= MAX_CONSECUTIVE_FAILURES) {
          setView("retry");
          return;
        }
        schedule();
        return;
      }
      failures = 0;
      setView(result.view);
      if (result.view === "ready") {
        setChatOpen(true);
        return;
      }
      if (TERMINAL.includes(result.view)) {
        setChatOpen(false);
        return;
      }
      schedule();
    };

    void run();
    return () => {
      controller.abort();
      if (timer) clearTimeout(timer);
    };
  }, [token, trialId, generation]);

  const recheck = useCallback(() => {
    setGeneration((g) => g + 1);
  }, []);

  const onCheckAgain = useCallback(() => {
    setView("checking");
    recheck();
    rootRef.current?.focus();
  }, [recheck]);

  // The chat reported that sending failed because the assistant (or a tool)
  // is unavailable (show maintenance now, keep checking) or that the trial
  // may be closed (ask the server, then show whatever it says).
  const onTrialUnavailable = useCallback(
    (reason: "unavailable" | "recheck") => {
      if (reason === "unavailable") setView("maintenance");
      recheck();
    },
    [recheck],
  );

  // Once chat has opened, anything but a fresh "ready" covers it, including
  // "checking": a re-check must not uncover a live composer before the server
  // has said the assistant is back.
  const overlay = chatOpen && view !== "ready";

  // Move focus into the notice when it covers the chat; give it back after.
  useEffect(() => {
    if (!overlay) return;
    restoreFocusRef.current = document.activeElement;
    rootRef.current?.focus();
    return () => {
      const prev = restoreFocusRef.current;
      restoreFocusRef.current = null;
      if (prev instanceof HTMLElement && prev.isConnected) prev.focus();
    };
  }, [overlay]);

  const chat = chatOpen ? (
    <div data-trial-chat {...(overlay ? { inert: true, "aria-hidden": true } : {})}>
      <HomeStockClient
        clientConfig={clientConfig}
        trialId={trialId}
        trialToken={token ?? undefined}
        onTrialUnavailable={onTrialUnavailable}
      />
    </div>
  ) : null;

  // The chat is always the first child of the same fragment, so toggling the
  // overlay never changes its position in the tree and never remounts it.
  const showLanding = !chatOpen || overlay;

  const copy = view === "checking" || view === "ready" ? null : LANDING_COPY[view];
  const loading = view === "checking" ? true : (copy?.loading ?? false);
  const title = clientConfig.chrome?.title;
  const logoSrc = clientConfig.chrome?.favicon;

  return (
    <>
      {chat}
      {showLanding ? (
        <main
          ref={rootRef}
          data-trial-landing
          data-view={view}
          {...(overlay ? { "data-overlay": "" } : {})}
          tabIndex={-1}
          className="trial-landing"
          aria-busy={loading}
        >
          <div className="dboot-brand">
            {logoSrc ? (
              // eslint-disable-next-line @next/next/no-img-element -- deployment mark, same markup as the boot loader
              <img src={logoSrc} alt="" width={40} height={40} className="dboot-brand-logo" />
            ) : null}
            {title ? <h1 className="dboot-brand-title">{title}</h1> : null}
            <div className="trial-landing-live" aria-live="polite" aria-atomic="true">
              {copy ? (
                <>
                  <div className="dboot-brand-status">
                    {loading ? <span className="dboot-brand-dot" aria-hidden="true" /> : null}
                    <span>{copy.status}</span>
                  </div>
                  <p className="trial-landing-description">{copy.description}</p>
                  {view === "maintenance" && lastChecked ? (
                    <p className="trial-landing-checked">
                      Last checked{" "}
                      {lastChecked.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}
                    </p>
                  ) : null}
                </>
              ) : loading ? (
                <div className="dboot-brand-status">
                  <span className="dboot-brand-dot" aria-hidden="true" />
                </div>
              ) : null}
            </div>
            {copy?.action ? (
              <button type="button" className="trial-landing-action" onClick={onCheckAgain}>
                {copy.action}
              </button>
            ) : null}
          </div>
        </main>
      ) : null}
    </>
  );
}
