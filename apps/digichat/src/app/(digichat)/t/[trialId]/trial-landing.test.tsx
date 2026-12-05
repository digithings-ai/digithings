// @vitest-environment happy-dom
/**
 * `/t/{id}` landing: fragment token, readiness polling, every state's copy,
 * reload, recovery, expiry, and the hand-off to chat on the same URL.
 */
import { act, fireEvent, render, screen } from "@testing-library/react";
import { useEffect, useState } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { DigichatClientConfig } from "@/lib/deploy-config";
import { MAX_CONSECUTIVE_FAILURES, POLL_BUDGET_MS } from "@/lib/trial-landing";

const chatLife = vi.hoisted(() => ({ mounts: 0, unmounts: 0 }));

vi.mock("../../home-stock-client", () => ({
  HomeStockClient: function HomeStockClient(props: {
    trialId?: string;
    trialToken?: string;
    onTrialUnavailable?: (reason: "unavailable" | "recheck") => void;
  }) {
    // Stand-ins for the real chat's in-memory conversation state.
    const [draft, setDraft] = useState("");
    useEffect(() => {
      chatLife.mounts += 1;
      return () => {
        chatLife.unmounts += 1;
      };
    }, []);
    return (
      <div data-testid="chat" data-trial={props.trialId} data-token={props.trialToken}>
        <input
          aria-label="draft"
          value={draft}
          onChange={(event) => setDraft(event.target.value)}
        />
        <button type="button" onClick={() => props.onTrialUnavailable?.("unavailable")}>
          send-unavailable
        </button>
        <button type="button" onClick={() => props.onTrialUnavailable?.("recheck")}>
          send-closed
        </button>
      </div>
    );
  },
}));

import { TrialLanding } from "./trial-landing";

const ID = "b8a589749b7d462fac20d17242be2db7";
const TOKEN = "tok_secret_value";
const URL_PATH = `/t/${ID}`;
const config = {
  chrome: { title: "synthetic-oem Chat", favicon: "/icons/synthetic-oem.svg" },
} as unknown as DigichatClientConfig;

type Step = { state: string } | { status: number } | "network";
let steps: Step[] = [];
const fetchMock = vi.fn();

function respond(step: Step | undefined): Promise<Response> {
  const s = step ?? steps[steps.length - 1];
  if (s === "network") return Promise.reject(new TypeError("network"));
  if ("state" in s) {
    return Promise.resolve(
      new Response(JSON.stringify({ state: s.state }), {
        status: 200,
        headers: { "content-type": "application/json" },
      }),
    );
  }
  return Promise.resolve(new Response(null, { status: s.status }));
}

function setUrl(hash = "") {
  window.history.replaceState(null, "", `${URL_PATH}${hash}`);
}

async function open(hash = `#k=${TOKEN}`) {
  setUrl(hash);
  const view = render(<TrialLanding clientConfig={config} trialId={ID} />);
  await settle();
  return view;
}

async function settle(ms = 0) {
  await act(async () => {
    await vi.advanceTimersByTimeAsync(ms);
  });
}

beforeEach(() => {
  chatLife.mounts = 0;
  chatLife.unmounts = 0;
  vi.useFakeTimers();
  vi.setSystemTime(new Date("2026-11-26T10:00:00Z"));
  window.sessionStorage.clear();
  steps = [{ state: "pending_resources" }];
  fetchMock.mockReset();
  fetchMock.mockImplementation(() => respond(steps.shift() ?? undefined));
  vi.stubGlobal("fetch", fetchMock);
});

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
  window.sessionStorage.clear();
  setUrl("");
});

const lastStep = (all: Step[]) => {
  steps = [...all];
  // Keep answering with the final step once the script runs out.
  fetchMock.mockImplementation(() => {
    const next = steps.length > 1 ? steps.shift() : steps[0];
    return respond(next);
  });
};

describe("token handling", () => {
  it("shows the unknown state without any request when no token is present", async () => {
    await open("");
    expect(screen.getByText("Link not found")).toBeInTheDocument();
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("sends the fragment token as a bearer header to the same-origin readiness route", async () => {
    await open();
    expect(fetchMock).toHaveBeenCalledTimes(1);
    const [url, init] = fetchMock.mock.calls[0] as [string, RequestInit];
    expect(url).toBe(`/api/trial/${ID}/chat-readiness`);
    expect(new Headers(init.headers).get("authorization")).toBe(`Bearer ${TOKEN}`);
    expect(init.cache).toBe("no-store");
    expect(url).not.toContain(TOKEN);
  });

  it("strips the token from the address bar and keeps it only in sessionStorage", async () => {
    await open();
    expect(window.location.hash).toBe("");
    expect(window.location.href).not.toContain(TOKEN);
    expect(window.location.pathname).toBe(URL_PATH);
    expect(document.body.textContent).not.toContain(TOKEN);
    expect(window.sessionStorage.length).toBe(1);
    expect(window.sessionStorage.getItem(window.sessionStorage.key(0) as string)).toBe(TOKEN);
  });

  it("reads the token back from sessionStorage after a reload", async () => {
    const first = await open();
    first.unmount();
    fetchMock.mockClear();
    setUrl("");
    render(<TrialLanding clientConfig={config} trialId={ID} />);
    await settle();
    const [, init] = fetchMock.mock.calls[0] as [string, RequestInit];
    expect(new Headers(init.headers).get("authorization")).toBe(`Bearer ${TOKEN}`);
  });

  it("shows the unknown state when the server does not know the token", async () => {
    steps = [{ status: 404 }];
    await open();
    expect(screen.getByText("Link not found")).toBeInTheDocument();
    await settle(60_000);
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });
});

describe("states (direct visit, then reload)", () => {
  it.each([
    ["pending_resources", "Setting up trial"],
    ["pending_chat", "Preparing chat"],
    ["failed", "Something went wrong"],
    ["expired", "Trial ended"],
    ["unavailable", "Chat is under maintenance"],
  ])("renders %s and renders it again on reload", async (state, status) => {
    steps = [{ state }];
    const first = await open();
    expect(screen.getByRole("status")).toHaveTextContent(status);
    expect(screen.queryByTestId("chat")).not.toBeInTheDocument();
    first.unmount();

    steps = [{ state }];
    setUrl("");
    render(<TrialLanding clientConfig={config} trialId={ID} />);
    await settle();
    expect(screen.getByText(status)).toBeInTheDocument();
  });

  const landing = () => document.querySelector("[data-trial-landing]") as HTMLElement;

  it.each([
    [[{ state: "pending_resources" }], "Setting up trial", false],
    [[{ state: "pending_chat" }], "Preparing chat", false],
    [[{ state: "unavailable" }], "Chat is under maintenance", false],
    [[{ state: "failed" }], "Something went wrong", false],
    [[{ state: "expired" }], "Trial ended", false],
    [[{ status: 404 }], "Link not found", false],
    [["network"], "Status check failed", true],
  ] as [Step[], string, boolean][])(
    "shows only the logo and one line for %o",
    async (script, line, hasControl) => {
      lastStep(script);
      await open();
      await settle(60_000);
      expect(screen.getByRole("status").textContent).toBe(line);
      expect(landing().querySelectorAll("p, h1, h2, h3")).toHaveLength(0);
      expect(landing().querySelectorAll("button")).toHaveLength(hasControl ? 1 : 0);
      expect(landing().textContent).toBe(hasControl ? `${line}Check again` : line);
      expect(landing().querySelectorAll("img")).toHaveLength(1);
    },
  );

  it("shows the synthetic-oem mark and a polite, atomic status line", async () => {
    await open();
    const logo = document.querySelector("img.dboot-brand-logo") as HTMLImageElement;
    expect(logo.getAttribute("src")).toBe("/icons/synthetic-oem.svg");
    expect(logo.getAttribute("alt")).toBe("synthetic-oem Chat");
    const live = screen.getByRole("status");
    expect(live.getAttribute("aria-live")).toBe("polite");
    expect(live.getAttribute("aria-atomic")).toBe("true");
    expect(live).toHaveTextContent("Setting up trial");
  });

  it("pulses only while working toward ready", async () => {
    steps = [{ state: "pending_chat" }];
    const a = await open();
    expect(document.querySelector(".dboot-brand-dot")).toBeInTheDocument();
    a.unmount();
    steps = [{ state: "failed" }];
    await open();
    expect(document.querySelector(".dboot-brand-dot")).not.toBeInTheDocument();
  });

  it("makes no progress claim before the first answer", () => {
    setUrl(`#k=${TOKEN}`);
    fetchMock.mockImplementation(() => new Promise(() => {}));
    render(<TrialLanding clientConfig={config} trialId={ID} />);
    expect(screen.queryByText("Setting up trial")).not.toBeInTheDocument();
    expect(screen.queryByText("Preparing chat")).not.toBeInTheDocument();
    expect(screen.getByRole("status")).toHaveTextContent("Checking trial");
  });
});

describe("open the link before ready, then the same link opens chat", () => {
  it("walks resources, setup and ready on one URL and opens chat once", async () => {
    lastStep([{ state: "pending_resources" }, { state: "pending_chat" }, { state: "ready" }]);
    await open();
    expect(screen.getByText("Setting up trial")).toBeInTheDocument();
    await settle(2_100);
    expect(screen.getByText("Preparing chat")).toBeInTheDocument();
    await settle(15_000);
    const chat = screen.getByTestId("chat");
    expect(chat).toHaveAttribute("data-trial", ID);
    expect(chat).toHaveAttribute("data-token", TOKEN);
    expect(window.location.pathname).toBe(URL_PATH);
    const calls = fetchMock.mock.calls.length;
    await settle(120_000);
    expect(fetchMock).toHaveBeenCalledTimes(calls);
    expect(screen.getAllByTestId("chat")).toHaveLength(1);
  });

  it("opens chat immediately when the link is ready on first open", async () => {
    steps = [{ state: "ready" }];
    await open();
    expect(screen.getByTestId("chat")).toBeInTheDocument();
  });

  it("reconnects from maintenance without a reload", async () => {
    lastStep([{ state: "unavailable" }, { state: "unavailable" }, { state: "ready" }]);
    await open();
    expect(screen.getByText("Chat is under maintenance")).toBeInTheDocument();
    await settle(20_000);
    expect(screen.getByTestId("chat")).toBeInTheDocument();
  });

  it("stops at expiry while polling", async () => {
    lastStep([{ state: "pending_chat" }, { state: "expired" }]);
    await open();
    await settle(20_000);
    expect(screen.getByText("Trial ended")).toBeInTheDocument();
    const calls = fetchMock.mock.calls.length;
    await settle(120_000);
    expect(fetchMock).toHaveBeenCalledTimes(calls);
  });
});

describe("status interruption", () => {
  it("recovers from one transient error without showing the retry state", async () => {
    lastStep(["network", { state: "pending_resources" }]);
    await open();
    expect(screen.queryByText("Status check failed")).not.toBeInTheDocument();
    await settle(20_000);
    expect(screen.getByText("Setting up trial")).toBeInTheDocument();
  });

  it.each([[{ status: 503 }], [{ status: 429 }], ["network" as const]])(
    "offers a retry after repeated failures (%o)",
    async (failure) => {
      lastStep([failure]);
      await open();
      await settle(60_000);
      expect(screen.getByText("Status check failed")).toBeInTheDocument();
      expect(screen.getByRole("button", { name: "Check again" })).toBeInTheDocument();
      expect(fetchMock).toHaveBeenCalledTimes(MAX_CONSECUTIVE_FAILURES);
      await settle(120_000);
      expect(fetchMock).toHaveBeenCalledTimes(MAX_CONSECUTIVE_FAILURES);
    },
  );

  it("keeps the last known state through a short interruption", async () => {
    lastStep([{ state: "pending_chat" }, "network", { state: "pending_chat" }]);
    await open();
    await settle(2_100);
    expect(screen.getByText("Preparing chat")).toBeInTheDocument();
  });

  it("Check again re-checks, moves focus to the status region and opens chat when ready", async () => {
    lastStep(["network"]);
    await open();
    await settle(60_000);
    lastStep([{ state: "ready" }]);
    fireEvent.click(screen.getByRole("button", { name: "Check again" }));
    await settle();
    expect(screen.getByTestId("chat")).toBeInTheDocument();
  });

  it("restores focus to the status region after Check again", async () => {
    lastStep(["network"]);
    await open();
    await settle(60_000);
    lastStep([{ state: "pending_resources" }]);
    const button = screen.getByRole("button", { name: "Check again" });
    button.focus();
    fireEvent.click(button);
    await settle();
    expect(document.activeElement).toBe(document.querySelector("[data-trial-landing]"));
  });
});

describe("bounds and cleanup", () => {
  it("stops polling after the time budget and offers a retry", async () => {
    lastStep([{ state: "pending_resources" }]);
    await open();
    await settle(POLL_BUDGET_MS + 60_000);
    expect(screen.getByRole("button", { name: "Check again" })).toBeInTheDocument();
    const calls = fetchMock.mock.calls.length;
    await settle(120_000);
    expect(fetchMock).toHaveBeenCalledTimes(calls);
  });

  it("backs off between polls", async () => {
    lastStep([{ state: "pending_resources" }]);
    await open();
    await settle(60_000);
    expect(fetchMock.mock.calls.length).toBeLessThan(10);
  });

  it("stops polling and aborts the in-flight check on leave", async () => {
    lastStep([{ state: "pending_resources" }]);
    const view = await open();
    const signal = (fetchMock.mock.calls[0] as [string, RequestInit])[1].signal as AbortSignal;
    view.unmount();
    expect(signal.aborted).toBe(true);
    const calls = fetchMock.mock.calls.length;
    await settle(120_000);
    expect(fetchMock).toHaveBeenCalledTimes(calls);
  });
});

describe("chat send fails because the assistant is unavailable", () => {
  it("shows maintenance in place, keeps the chat mounted and reconnects on ready", async () => {
    lastStep([{ state: "ready" }]);
    await open();
    fetchMock.mockClear();
    lastStep([{ state: "unavailable" }, { state: "ready" }]);
    fireEvent.click(screen.getByText("send-unavailable"));
    await settle();
    expect(screen.getByText("Chat is under maintenance")).toBeInTheDocument();
    expect(screen.queryByText(/assistant unavailable/i)).not.toBeInTheDocument();
    expect(screen.getByTestId("chat")).toBeInTheDocument();
    await settle(30_000);
    expect(screen.queryByText("Chat is under maintenance")).not.toBeInTheDocument();
    expect(screen.getByTestId("chat")).toBeInTheDocument();
  });

  const chatBox = () => document.querySelector("[data-trial-chat]") as HTMLElement;
  const draft = () => screen.getByLabelText("draft") as HTMLInputElement;

  it("keeps the same chat instance and its state across ready, maintenance and ready", async () => {
    lastStep([{ state: "ready" }]);
    await open();
    fireEvent.change(draft(), { target: { value: "keep-me" } });
    expect(chatLife.mounts).toBe(1);
    expect(chatBox()).not.toHaveAttribute("inert");

    lastStep([{ state: "unavailable" }, { state: "ready" }]);
    fireEvent.click(screen.getByText("send-unavailable"));
    await settle();
    expect(screen.getByText("Chat is under maintenance")).toBeInTheDocument();
    expect(chatBox()).toHaveAttribute("inert");
    expect(chatBox()).toHaveAttribute("aria-hidden", "true");
    expect(draft().value).toBe("keep-me");

    await settle(30_000);
    expect(screen.queryByText("Chat is under maintenance")).not.toBeInTheDocument();
    expect(chatBox()).not.toHaveAttribute("inert");
    expect(draft().value).toBe("keep-me");
    expect(chatLife.mounts).toBe(1);
    expect(chatLife.unmounts).toBe(0);
  });

  it("keeps the chat inert through Check again until the server says ready", async () => {
    lastStep([{ state: "ready" }]);
    await open();
    lastStep(["network"]);
    fireEvent.click(screen.getByText("send-unavailable"));
    await settle(60_000);
    expect(screen.getByText("Status check failed")).toBeInTheDocument();
    expect(chatBox()).toHaveAttribute("inert");

    let answer: (res: Response) => void = () => {};
    fetchMock.mockImplementation(() => new Promise<Response>((resolve) => (answer = resolve)));
    fireEvent.click(screen.getByRole("button", { name: "Check again" }));
    await settle();
    expect(chatBox()).toHaveAttribute("inert");
    expect(chatBox()).toHaveAttribute("aria-hidden", "true");

    await act(async () => {
      answer(
        new Response(JSON.stringify({ state: "ready" }), {
          status: 200,
          headers: { "content-type": "application/json" },
        }),
      );
      await vi.advanceTimersByTimeAsync(0);
    });
    expect(chatBox()).not.toHaveAttribute("inert");
    expect(screen.queryByRole("button", { name: "Check again" })).not.toBeInTheDocument();
    expect(chatLife.mounts).toBe(1);
  });

  it("re-checks readiness after a closed or unknown refusal and shows the real state", async () => {
    lastStep([{ state: "ready" }]);
    await open();
    lastStep([{ state: "expired" }]);
    fireEvent.click(screen.getByText("send-closed"));
    await settle(5_000);
    expect(screen.getByText("Trial ended")).toBeInTheDocument();
    expect(screen.queryByTestId("chat")).not.toBeInTheDocument();
  });
});
