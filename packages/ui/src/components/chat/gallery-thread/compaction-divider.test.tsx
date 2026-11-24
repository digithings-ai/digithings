// @vitest-environment happy-dom
import {
  AssistantRuntimeProvider,
  type ChatModelAdapter,
  useLocalRuntime,
} from "@assistant-ui/react";
import { act } from "react";
import { createRoot } from "react-dom/client";
import { afterEach, describe, expect, it } from "vitest";

import { DigichatThread } from "../DigichatThread";
import { EmbedChatPrefsProvider, type EmbedChatPrefsApi } from "../stock/embed-chat-prefs";
import { lastCompactionIndex } from "./thread.aui";

const adapter: ChatModelAdapter = {
  async run() {
    return { content: [{ type: "text", text: "ok" }] };
  },
};

const initialMessages = [
  { id: "q1", role: "user" as const, content: [{ type: "text" as const, text: "first question" }] },
  { id: "a1", role: "assistant" as const, content: [{ type: "text" as const, text: "first answer" }] },
  { id: "q2", role: "user" as const, content: [{ type: "text" as const, text: "second question" }] },
  { id: "a2", role: "assistant" as const, content: [{ type: "text" as const, text: "second answer" }] },
];

function Harness({ prefs }: { prefs: Partial<EmbedChatPrefsApi> }) {
  const runtime = useLocalRuntime(adapter, { initialMessages });
  return (
    <AssistantRuntimeProvider runtime={runtime}>
      <EmbedChatPrefsProvider value={{ prefs: { language: "en" }, ...prefs } as EmbedChatPrefsApi}>
        <DigichatThread welcome="hi" placeholder="Ask" />
      </EmbedChatPrefsProvider>
    </AssistantRuntimeProvider>
  );
}

async function mount(prefs: Partial<EmbedChatPrefsApi>) {
  const host = document.createElement("div");
  document.body.append(host);
  const root = createRoot(host);
  await act(async () => {
    root.render(<Harness prefs={prefs} />);
  });
  return { host, unmount: () => act(() => root.unmount()) };
}

afterEach(() => document.body.replaceChildren());

describe("compaction point", () => {
  it("finds the latest divider in transcript order", () => {
    const messages = [{ id: "q1" }, { id: "a1" }, { id: "q2" }, { id: "a2" }];
    expect(lastCompactionIndex(messages, undefined)).toBe(-1);
    expect(lastCompactionIndex(messages, new Set())).toBe(-1);
    expect(lastCompactionIndex(messages, new Set(["a1"]))).toBe(1);
    expect(lastCompactionIndex(messages, new Set(["a2", "a1"]))).toBe(3);
  });

  it("dims what precedes the divider and labels the cut", async () => {
    const { host, unmount } = await mount({ compactionDividers: new Set(["a1"]) });
    const dimmed = [...host.querySelectorAll("[data-compacted]")].map((n) => n.textContent ?? "");
    expect(dimmed).toHaveLength(2);
    expect(dimmed.join(" ")).toContain("first question");
    expect(dimmed.join(" ")).toContain("first answer");
    expect(dimmed.join(" ")).not.toContain("second");
    const divider = host.querySelector("[role=separator]");
    expect(divider?.getAttribute("aria-label")).toBe("Context compacted");
    expect(divider?.textContent).toBe("Earlier messages are no longer in context");
    expect(host.textContent).not.toContain("Compacting");
    unmount();
  });

  it("shows only the progress step while compacting, with no divider or dimming", async () => {
    const { host, unmount } = await mount({ compactingAfter: "a2", compactionDividers: new Set() });
    expect(host.querySelector("[role=status]")?.textContent).toContain("Compacting…");
    expect(host.querySelector("[role=separator]")).toBeNull();
    expect(host.querySelector("[data-compacted]")).toBeNull();
    unmount();
  });

  it("leaves an uncompacted thread untouched", async () => {
    const { host, unmount } = await mount({});
    expect(host.querySelector("[data-compacted]")).toBeNull();
    expect(host.querySelector("[role=separator]")).toBeNull();
    expect(host.textContent).toContain("second answer");
    unmount();
  });
});
