// @vitest-environment happy-dom
import {
  AssistantRuntimeProvider,
  type ChatModelAdapter,
  unstable_useSlashCommandAdapter,
  useLocalRuntime,
} from "@assistant-ui/react";
import { act, useMemo } from "react";
import { createRoot } from "react-dom/client";
import { afterEach, describe, expect, it, vi } from "vitest";

import { DigichatThread } from "../DigichatThread";

// The slash picker is the root of the command menu. ArrowLeft means "up one
// level", so there it does nothing (it used to close the picker, REF-4599);
// Escape closes it and clears the `/…` text so no stale command is left in
// the composer. A synthetic key on `document` never reaches the composer, so
// these tests drive the real control with key presses on the focused
// textarea.
const adapter: ChatModelAdapter = {
  async run() {
    return { content: [{ type: "text", text: "ok" }] };
  },
};

function Harness() {
  const runtime = useLocalRuntime(adapter);
  const slash = unstable_useSlashCommandAdapter({
    commands: [{ id: "clear", label: "Clear", execute: vi.fn() }],
  });
  const slashTrigger = useMemo(
    () => ({ adapter: slash.adapter, action: slash.action }),
    [slash],
  );
  return (
    <AssistantRuntimeProvider runtime={runtime}>
      <DigichatThread
        welcome="inspect this"
        placeholder="Ask digithings…"
        onComposerSubmit={vi.fn()}
        slash={slashTrigger}
      />
    </AssistantRuntimeProvider>
  );
}

async function mount() {
  const host = document.createElement("div");
  document.body.append(host);
  const root = createRoot(host);
  await act(async () => {
    root.render(<Harness />);
  });
  return {
    host,
    unmount: () => act(() => root.unmount()),
  };
}

async function typeInto(host: HTMLElement, text: string) {
  const input = host.querySelector<HTMLTextAreaElement>("textarea");
  if (!input) throw new Error("composer textarea not found");
  await act(async () => {
    const setter = Object.getOwnPropertyDescriptor(
      window.HTMLTextAreaElement.prototype,
      "value",
    )?.set;
    setter?.call(input, text);
    input.dispatchEvent(new Event("input", { bubbles: true }));
  });
  return input;
}

function picker(host: HTMLElement) {
  return host.querySelector('[data-slot="composer-trigger-popover"]');
}

afterEach(() => {
  document.body.replaceChildren();
});

describe("gallery composer trigger popover", () => {
  it("ArrowLeft is a no-op on the slash picker: it is the root, so nothing is above it", async () => {
    const { host, unmount } = await mount();
    const input = await typeInto(host, "/");

    expect(picker(host)).toBeTruthy();

    await act(async () => {
      input.dispatchEvent(
        new KeyboardEvent("keydown", { key: "ArrowLeft", bubbles: true }),
      );
    });

    expect(picker(host)).toBeTruthy();
    expect(input.value).toBe("/");

    unmount();
  });

  it("Escape closes the slash picker and clears the slash text", async () => {
    const { host, unmount } = await mount();
    const input = await typeInto(host, "/cle");

    expect(picker(host)).toBeTruthy();

    await act(async () => {
      input.dispatchEvent(
        new KeyboardEvent("keydown", { key: "Escape", bubbles: true }),
      );
    });

    expect(picker(host)).toBeNull();
    expect(input.value).toBe("");

    unmount();
  });

  it("a click outside closes the slash picker and clears the slash text", async () => {
    const { host, unmount } = await mount();
    const input = await typeInto(host, "/cle");
    expect(picker(host)).toBeTruthy();

    await act(async () => {
      document.body.dispatchEvent(new Event("pointerdown", { bubbles: true }));
    });

    expect(input.value).toBe("");
    unmount();
  });

  it("a click inside the composer leaves the slash text alone", async () => {
    const { host, unmount } = await mount();
    const input = await typeInto(host, "/cle");

    await act(async () => {
      input.dispatchEvent(new Event("pointerdown", { bubbles: true }));
    });

    expect(input.value).toBe("/cle");
    expect(picker(host)).toBeTruthy();
    unmount();
  });
});
