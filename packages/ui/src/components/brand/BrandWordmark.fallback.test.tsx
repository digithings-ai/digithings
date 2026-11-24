// @vitest-environment happy-dom
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, describe, expect, it, vi } from "vitest";

import { BrandWordmark } from "./BrandWordmark";

/** Minimal Image stub: fires onload/onerror synchronously when src is set. */
class StubImage {
  static fail = true;
  static count = 0;
  onload: (() => void) | null = null;
  onerror: (() => void) | null = null;

  constructor() {
    StubImage.count++;
  }

  set src(_value: string) {
    if (StubImage.fail) this.onerror?.();
    else this.onload?.();
  }
}

let host: HTMLDivElement;
let root: Root;

afterEach(() => {
  root?.unmount();
  host?.remove();
  vi.unstubAllGlobals();
});

async function mount(mask?: string) {
  StubImage.count = 0;
  host = document.createElement("div");
  document.body.append(host);
  root = createRoot(host);
  await act(async () => {
    root.render(mask === undefined ? <BrandWordmark /> : <BrandWordmark mask={mask} />);
  });
  return host;
}

describe("BrandWordmark mask failure", () => {
  it("falls back to the text wordmark when a caller-supplied mask 404s", async () => {
    vi.stubGlobal("Image", StubImage);
    StubImage.fail = true;

    const el = await mount("/missing/wordmark-mask.svg");

    expect(StubImage.count, "caller-supplied mask is probed").toBe(1);
    expect(el.querySelector(".terminal-wordmark")?.textContent).toBe("digithings");
    expect(el.querySelector('[role="img"]')?.getAttribute("aria-label")).toBe("digithings");
    expect(el.querySelector(".brand-wordmark")).toBeNull();
    expect(el.querySelector(".brand-wordmark-text")).toBeTruthy();
  });

  it("keeps the mask and renders no text fallback when it loads", async () => {
    vi.stubGlobal("Image", StubImage);
    StubImage.fail = false;

    const el = await mount("/chat/wordmark-mask.svg");

    expect(StubImage.count).toBe(1);
    expect(el.querySelector(".terminal-wordmark")).toBeNull();
    expect(el.querySelector(".brand-wordmark")?.getAttribute("style")).toContain(
      "/chat/wordmark-mask.svg",
    );
  });

  it("never probes or falls back for the inline default mask", async () => {
    vi.stubGlobal("Image", StubImage);
    StubImage.fail = true;

    const el = await mount();

    expect(StubImage.count, "inline mask cannot fail").toBe(0);
    expect(el.querySelector(".terminal-wordmark")).toBeNull();
    expect(el.querySelector(".brand-wordmark")?.getAttribute("style")).toContain(
      "data:image/svg+xml,",
    );
  });
});
