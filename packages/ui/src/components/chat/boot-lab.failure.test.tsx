// @vitest-environment happy-dom
import { afterEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, waitFor } from "@testing-library/react";
import * as React from "react";

// Test-env only: packages/ui/src/hero-banner ships no tsconfig, so vitest
// compiles its JSX with the classic runtime while production (Next.js) uses
// automatic. The mock also keeps this test off the real banner implementation.
(globalThis as unknown as Record<string, unknown>).React ??= React;

vi.mock("@digithings-ai/ui/hero-banner/web", () => ({
  HeroBanner: () => <div data-testid="hero-banner" />,
}));

import { BootLabOverlay } from "./boot-lab";
import { signalDigichatBootStep } from "./boot-signal";

const parentDescriptor = Object.getOwnPropertyDescriptor(window, "parent");

afterEach(() => {
  cleanup();
  if (parentDescriptor) {
    Object.defineProperty(window, "parent", parentDescriptor);
  } else {
    delete (window as unknown as Record<string, unknown>).parent;
  }
  window.history.replaceState({}, "", "/");
  document.documentElement.removeAttribute("data-digichat-ready");
  document.documentElement.removeAttribute("data-digichat-boot-steps");
  vi.unstubAllGlobals();
});

/** Motion stays on so the real tool-chain choreography runs. Reducing motion
 *  would paint the chain instantly but leave its completion state untouched,
 *  which is unrelated to the failure/recovery behaviour under test here. */
function stubMotion() {
  vi.stubGlobal("matchMedia", (query: string) => ({
    matches: false,
    media: query,
    onchange: null,
    addEventListener: () => {},
    removeEventListener: () => {},
    addListener: () => {},
    removeListener: () => {},
    dispatchEvent: () => false,
  }));
}

/** `window.parent !== window` is what makes the overlay treat itself as an
 *  embedded surface waiting for the app's `digichat:ready` handshake. */
function stubEmbedded() {
  Object.defineProperty(window, "parent", {
    configurable: true,
    value: {} as Window,
  });
}

describe("BootLabOverlay — embedded boot failure recovery", () => {
  it("settles when the app reports a boot failure, so the shell is not hidden forever", async () => {
    stubMotion();
    stubEmbedded();
    const onSettled = vi.fn();

    render(
      <BootLabOverlay
        variant="tooltask"
        ready={true}
        onSettled={onSettled}
      />,
    );
    window.dispatchEvent(new Event("digichat:boot-failed"));
    // Real milestones, so the chain finishes on the shortest honest timeline.
    signalDigichatBootStep("config");
    signalDigichatBootStep("runtime");
    signalDigichatBootStep("services");

    await waitFor(() => expect(onSettled).toHaveBeenCalledTimes(1), {
      timeout: 4000,
    });
  });

  it("settles when the embedded handshake cap is reached, so the chat is revealed", async () => {
    stubMotion();
    stubEmbedded();
    window.history.replaceState({}, "", "/?bootfail=0.02");
    const onSettled = vi.fn();

    render(
      <BootLabOverlay
        variant="tooltask"
        ready={true}
        onSettled={onSettled}
      />,
    );
    signalDigichatBootStep("config");
    signalDigichatBootStep("runtime");
    signalDigichatBootStep("services");

    await waitFor(() => expect(onSettled).toHaveBeenCalledTimes(1), {
      timeout: 4000,
    });
  });
});
