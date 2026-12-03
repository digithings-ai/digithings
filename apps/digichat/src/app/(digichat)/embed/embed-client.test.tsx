// @vitest-environment happy-dom
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { act, createElement } from "react";
import { createRoot } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { UIMessage } from "ai";
import type { EmbedTenantClientConfig } from "@/lib/embed-client-config";
import { EMBED_FREE_TURN_LIMIT, resolveEmbedHost, writeTurns } from "@/lib/embed-gate";
import {
  DEFAULT_GATE_NAMESPACE,
  gatedMessageType,
  PARENT_GATE_TIMEOUT_MS,
} from "@/lib/embed-trial-messages";
import EmbedClient, {
  embedParentOrigin,
  readTrialProofMessage,
  TRIAL_PROOF_MESSAGE_TYPE,
} from "./embed-client";

const embedClientSrc = readFileSync(join(__dirname, "embed-client.tsx"), "utf8");

/**
 * The source with its comments removed.
 *
 * A pin that reads a comment reads nothing: a comment can carry the marker
 * (the pin would read the prose while the wiring says something else) and a
 * word in prose can stand in for the wiring (the pin would pass on code that
 * no longer names the backend). The comments become spaces, so the code keeps
 * its place and the line of a site does not move.
 */
function codeOnly(source: string): string {
  let out = "";
  let i = 0;
  let quote: string | null = null;
  while (i < source.length) {
    const ch = source.charAt(i);
    const next = source.charAt(i + 1);
    if (quote !== null) {
      out += ch;
      if (ch === "\\" && i + 1 < source.length) {
        out += next;
        i += 2;
        continue;
      }
      if (ch === quote) quote = null;
      i += 1;
      continue;
    }
    if (ch === '"' || ch === "'" || ch === "`") {
      quote = ch;
      out += ch;
      i += 1;
      continue;
    }
    if (ch === "/" && next === "/") {
      while (i < source.length && source.charAt(i) !== "\n") {
        out += " ";
        i += 1;
      }
      continue;
    }
    if (ch === "/" && next === "*") {
      while (
        i < source.length &&
        !(source.charAt(i) === "*" && source.charAt(i + 1) === "/")
      ) {
        out += source.charAt(i) === "\n" ? "\n" : " ";
        i += 1;
      }
      out += "  ";
      i += 2;
      continue;
    }
    out += ch;
    i += 1;
  }
  return out;
}

/**
 * The expression that wires the provider label.
 *
 * The wiring is one property, so the expression is the whole statement: it
 * ends at the first comma or semicolon outside brackets and parentheses, so
 * a call that spans several lines is captured whole. The marker has to
 * appear exactly once: a second site fails loudly instead of quietly
 * re-targeting the pin.
 */
function providerLabelExpression(code: string): string {
  // The label is named once in the file. A second mention - a second
  // property, an assignment, a computed key - is a second naming of it,
  // wherever it is written. Reading the tenant's configured label
  // (`chrome.providerLabel`) is an input to that naming, not a second one.
  const mentions = (code.replace(/\bchrome\.providerLabel\b/g, "").match(/providerLabel/g) ?? [])
    .length;
  const sites = [...code.matchAll(/providerLabel\s*:/g)];
  if (mentions !== 1 || sites.length !== 1) {
    throw new Error(
      `the source names the provider label ${mentions} time(s), expected once`,
    );
  }
  const at = (sites[0].index ?? 0) + sites[0][0].length;
  const rest = code.slice(at);
  let depth = 0;
  let quote: string | null = null;
  for (let i = 0; i < rest.length; i++) {
    const ch = rest.charAt(i);
    if (quote !== null) {
      if (ch === quote) quote = null;
      continue;
    }
    if (ch === '"' || ch === "'" || ch === "`") {
      quote = ch;
      continue;
    }
    if (ch === "(" || ch === "[" || ch === "{") {
      depth++;
      continue;
    }
    if (ch === ")" || ch === "]" || ch === "}") {
      depth--;
      if (depth < 0) break;
      continue;
    }
    if (depth === 0 && (ch === "," || ch === ";")) {
      return rest.slice(0, i).trim();
    }
  }
  return rest.trim();
}

/** The expression without the whitespace and the casts formatting may change. */
function normalised(expression: string): string {
  return expression
    .replace(/\s+/g, " ")
    .replace(/\(\s+/g, "(")
    .replace(/\s+\)/g, ")")
    .replace(/,\)/g, ")")
    .replace(/\s+as\s+[A-Za-z_$][\w$]*/g, "")
    .trim();
}

// ---------------------------------------------------------------------------
// The shared transport harness.
//
// The transport is captured rather than reimplemented: the assertions run
// against the real closure the hook builds.
//
// @testing-library/react's renderHook is not used: it is hoisted to the
// repo-root node_modules and resolves a different react copy than the
// files under test, which trips React's "Invalid hook call". The hand-rolled
// harness below renders with the same local react the hook uses.
// ---------------------------------------------------------------------------

type PrepareSendMessagesRequestResult = {
  headers: Record<string, string>;
  body: unknown;
};
type PrepareSendMessagesRequestFn = (args: {
  messages: UIMessage[];
  body?: unknown;
  trigger?: "submit-message" | "regenerate-message";
}) => PrepareSendMessagesRequestResult | Promise<PrepareSendMessagesRequestResult>;

type CapturedTransportConfig = {
  prepareSendMessagesRequest: PrepareSendMessagesRequestFn;
  fetch?: typeof fetch;
};

let capturedTransportConfig: CapturedTransportConfig | undefined;

function readCapturedTransportConfig(): CapturedTransportConfig | undefined {
  return capturedTransportConfig;
}

const warmFetchMock = vi.hoisted(() => vi.fn());

vi.mock("@ai-sdk/react", () => ({
  useChat: vi.fn(() => ({
    id: "test-chat",
    messages: [],
    sendMessage: vi.fn(),
    status: "ready",
    error: undefined,
    regenerate: vi.fn(),
    setMessages: vi.fn(),
    stop: vi.fn(),
  })),
}));

vi.mock("@assistant-ui/ai-sdk", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@assistant-ui/ai-sdk")>();
  return {
    ...actual,
    AssistantChatTransport: vi.fn().mockImplementation(function (config: unknown) {
      capturedTransportConfig = config as CapturedTransportConfig;
      return new actual.AssistantChatTransport(
        config as ConstructorParameters<typeof actual.AssistantChatTransport>[0],
      );
    }),
    useAISDKRuntime: () => ({ kind: "runtime" }),
  };
});

vi.mock("@/lib/warmup-gate", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/warmup-gate")>();
  return { ...actual, warmFetch: warmFetchMock };
});

vi.mock("next/navigation", () => ({
  useSearchParams: () => new URLSearchParams(),
}));

// The model header is set in EmbedChat, before this shell paints. The shell
// needs a live assistant runtime, which this file does not build.
vi.mock("@/components/stock/product-shell", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/components/stock/product-shell")>();
  return { ...actual, ProductStockShell: () => null };
});

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

async function preparedHeaders(): Promise<Headers> {
  const config = readCapturedTransportConfig();
  if (!config) {
    throw new Error("the transport was never constructed");
  }
  const result = await config.prepareSendMessagesRequest({
    messages: [],
    body: undefined,
  });
  return new Headers(result.headers);
}

// ---------------------------------------------------------------------------
// REF-4879: the composer provider chip on the embed surface.
//
// The chip names the backend that serves the chat (ARCHITECTURE.md, "The
// composer provider chip names the backend that serves the chat"). The embed
// surface is the only one that can name its own backend, so its label has to
// follow the session: the own-key provider while a key is set, the backend
// type otherwise.
//
// The wiring is pinned from the source, the house pattern of this file. It
// has to be: the rendered chip reads the same label whether the wiring
// derives it or hard-codes today's value, so a render cannot see the
// difference - only the source can.
// ---------------------------------------------------------------------------

describe("the embed composer provider chip", () => {
  it("derives the label from the BYOK state, the serving backend and the tenant config, not from a literal", () => {
    const wiring = normalised(providerLabelExpression(codeOnly(embedClientSrc)));
    // The whole wiring, pinned: the shared helper owns the naming, the
    // own-key provider comes first and is not inverted, the backend that
    // serves the chat comes second, the tenant's configured label third, and
    // no literal names a backend.
    expect(wiring).toBe(
      "backendLabel(byokIsSet ? byokProvider : null, stockClient.backendType, stockClient.chrome.providerLabel)",
    );
  });

  it("reads the naming helper from its one home, not from a local copy", () => {
    const code = codeOnly(embedClientSrc);
    const helperImport =
      /import\s*\{[^}]*\bbackendLabel\b[^}]*\}\s*from\s*["'](?:@\/lib\/|\.{1,2}\/)*provider-label["']/g;
    // The helper is named twice: in the import and in the wiring. A local
    // copy, a shadowed parameter or a destructured binding would name it a
    // third time.
    expect((code.match(/\bbackendLabel\b/g) ?? []).length).toBe(2);
    expect(code.match(helperImport)).toHaveLength(1);
  });
});

/**
 * Live house tenant: empty model list, plus a curated default. Seeding that
 * default would send X-Digi-Model. Develop's empty-list seed does not.
 */
const HOUSE_TENANT: EmbedTenantClientConfig = {
  slug: "digithings",
  gateMode: "ungated",
  theme: "dark",
  skin: "digichat",
  accent: null,
  attribution: true,
  backendType: "digigraph",
  models: { available: [], default: "deepseek/deepseek-v4.1-flash-1017" },
};

describe("a default house turn sends no X-Digi-Model", () => {
  beforeEach(() => {
    capturedTransportConfig = undefined;
    document.cookie = "digichat_byok_pref=; path=/; max-age=0";
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new Error("offline")));
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("omits the header when the embed client seeds an empty house list", async () => {
    const code = codeOnly(embedClientSrc);
    expect(code).toMatch(/model:\s*sessionModelSeed\(/);
    expect(code).toMatch(/modelSentOnTurn\(\s*chatPrefsRef\.current\.model/);
    expect(code).toMatch(/showContextMeter:\s*contextMeterEnabled\(/);
    expect(code).toMatch(
      /meterModel:\s*contextMeterModel\(\{\s*sessionModel:\s*modelSentOnTurn\(\s*chatPrefs\.model/,
    );

    const container = document.createElement("div");
    document.body.appendChild(container);
    const root = createRoot(container);
    await act(async () => {
      root.render(createElement(EmbedClient, { initialTenantCfg: HOUSE_TENANT }));
    });
    try {
      const headers = await preparedHeaders();
      expect(headers.get("X-Digi-Model")).toBeNull();
      expect(headers.get("X-BYOK-Model")).toBeNull();
    } finally {
      await act(async () => {
        root.unmount();
      });
      container.remove();
    }
  });
});

// REF-3585: the invite-gated tenantb page is served at a bare /chat/tenantb (the edge
// rewrites it to /embed?host=…), so the client's URL has no ?host= while the
// server rendered with one. The server hands the host down; the client must
// use it, or it hydrates as a host-less embed and names the wrong host.
describe("the server-rendered host when the URL has none", () => {
  beforeEach(() => {
    capturedTransportConfig = undefined;
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new Error("offline")));
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("names the server's host on every turn", async () => {
    const container = document.createElement("div");
    document.body.appendChild(container);
    const root = createRoot(container);
    await act(async () => {
      root.render(
        createElement(EmbedClient, {
          initialTenantCfg: HOUSE_TENANT,
          initialHost: "tenantb.example.com",
        }),
      );
    });
    try {
      const headers = await preparedHeaders();
      expect(headers.get("X-Embed-Host") ?? "").toContain("tenantb.example.com");
      // The client never holds the invite: the edge adds it from the cookie.
      expect(headers.get("X-Embed-Token")).toBeNull();
    } finally {
      await act(async () => {
        root.unmount();
      });
      container.remove();
    }
  });

  it("lets the URL's own ?host= win over the server's", () => {
    const code = codeOnly(embedClientSrc);
    expect(code).toMatch(
      /const host = searchParams\.get\("host"\) \?\? \(initialHost \|\| undefined\);/,
    );
  });
});

describe("the free-turn counter charges per outgoing request", () => {
  const code = codeOnly(embedClientSrc);

  it("hands the charge to the hook, which prepares every request", () => {
    expect(code).toContain("onTurnCharge:");
  });

  it("charges in exactly one place, so a turn is never counted twice", () => {
    const calls = code.match(/armGateCharge\(\)/g) ?? [];
    expect(calls).toHaveLength(1);
  });

  it("no longer charges from the composer gate, which only one path reaches", () => {
    expect(code).toMatch(/onAllowSend: \(\) => \{\s*emit\(/);
  });
});

// Trial proof presenter (REF-4523).
//
// The embedding page hands over a server-signed, host-scoped trial proof over
// postMessage. The client holds it in memory only and reads it at send time.
//
// Two things are pinned here:
//   1. the message gate — a proof is only taken from the origin we serve, from
//      the `proof` field, and never for another host;
//   2. the in-memory-only rule — the proof never reaches storage and never
//      reaches a URL.

/** Code lines only — comments state the rule, they do not implement it. */
function codeLinesOf(source: string): string[] {
  return source
    .split("\n")
    .filter((line) => {
      const trimmed = line.trim();
      return (
        trimmed.length > 0 &&
        !trimmed.startsWith("//") &&
        !trimmed.startsWith("*") &&
        !trimmed.startsWith("/*")
      );
    });
}

const proofCodeLines = codeLinesOf(embedClientSrc).filter((line) =>
  /trialProof|getTrialProof|TRIAL_PROOF|trial:proof/.test(line),
);

describe("embed parent origin", () => {
  it("derives the origin of the page that embeds us", () => {
    expect(embedParentOrigin("https://tenant.example")).toBe("https://tenant.example");
    expect(embedParentOrigin("tenant.example")).toBe("https://tenant.example");
  });

  it("drops the path when the host is given as a full URL", () => {
    expect(embedParentOrigin("https://tenant.example/chat?a=1")).toBe(
      "https://tenant.example",
    );
  });

  it("has no origin when no host is served", () => {
    expect(embedParentOrigin(undefined)).toBeNull();
    expect(embedParentOrigin("   ")).toBeNull();
  });
});

describe("readTrialProofMessage", () => {
  const options = {
    parentOrigin: "https://tenant.example",
    servingHost: "https://tenant.example",
  };

  it("takes the proof from the origin we serve", () => {
    const proof = readTrialProofMessage(
      {
        origin: "https://tenant.example",
        data: { type: TRIAL_PROOF_MESSAGE_TYPE, proof: "hmac.trial.proof" },
      },
      options,
    );
    expect(proof).toBe("hmac.trial.proof");
  });

  it("ignores a proof posted from another origin", () => {
    const proof = readTrialProofMessage(
      {
        origin: "https://evil.example",
        data: { type: TRIAL_PROOF_MESSAGE_TYPE, proof: "hmac.trial.proof" },
      },
      options,
    );
    expect(proof).toBeNull();
  });

  it("ignores a message of another type", () => {
    const proof = readTrialProofMessage(
      {
        origin: "https://tenant.example",
        data: { type: "digichat:plan-tier", proof: "hmac.trial.proof" },
      },
      options,
    );
    expect(proof).toBeNull();
  });

  it("ignores an empty proof", () => {
    const proof = readTrialProofMessage(
      {
        origin: "https://tenant.example",
        data: { type: TRIAL_PROOF_MESSAGE_TYPE, proof: "   " },
      },
      options,
    );
    expect(proof).toBeNull();
  });

  it("rejects a proof sent under another field name", () => {
    const proof = readTrialProofMessage(
      {
        origin: "https://tenant.example",
        data: { type: TRIAL_PROOF_MESSAGE_TYPE, token: "hmac.trial.proof" },
      },
      options,
    );
    expect(proof).toBeNull();
  });

  it("ignores a proof that names another host", () => {
    const proof = readTrialProofMessage(
      {
        origin: "https://tenant.example",
        data: {
          type: TRIAL_PROOF_MESSAGE_TYPE,
          proof: "hmac.trial.proof",
          host: "https://other.example",
        },
      },
      options,
    );
    expect(proof).toBeNull();
  });

  it("accepts a proof that names the host we serve in another spelling", () => {
    const proof = readTrialProofMessage(
      {
        origin: "https://tenant.example",
        data: {
          type: TRIAL_PROOF_MESSAGE_TYPE,
          proof: "hmac.trial.proof",
          host: "tenant.example",
        },
      },
      options,
    );
    expect(proof).toBe("hmac.trial.proof");
  });
});

describe("trial proof is held in memory only", () => {
  it("pins the code that carries the proof", () => {
    expect(proofCodeLines.length).toBeGreaterThan(0);
  });

  it("never writes the proof to storage", () => {
    for (const line of proofCodeLines) {
      expect(line).not.toMatch(/localStorage|sessionStorage|setItem|getItem|indexedDB/);
    }
  });

  it("never puts the proof in a URL", () => {
    for (const line of proofCodeLines) {
      expect(line).not.toMatch(/new URL\(|searchParams|href|location\.|URLSearchParams/);
    }
  });

  it("keeps the proof in a ref and reads it through a getter", () => {
    expect(embedClientSrc).toMatch(/useRef<string \| null>\(null\)/);
    expect(embedClientSrc).toMatch(/const getTrialProof = useCallback\(\(\) => trialProofRef\.current/);
    expect(embedClientSrc).toMatch(/getTrialProof,/);
  });

  it("never clears the proof on the unlock path", () => {
    // The page posts the proof before the unlock, so the proof is still
    // needed when the unlock arrives: no line that touches the proof may
    // be driven by the unlock.
    for (const line of proofCodeLines) {
      expect(line).not.toMatch(/unlock/i);
    }
  });

  it("uses a message type that names no client", () => {
    expect(TRIAL_PROOF_MESSAGE_TYPE).toBe("trial:proof");
  });
});

/**
 * A reload after the free questions are spent must not hand back a composer
 * that only discovers the gate on the next submit: the counter is persisted
 * per host, so the gate is restored as soon as the tenant resolves.
 */
describe("a reload with the free turns already spent", () => {
  const HOST = "dev.datatap.stream";
  const TRIAL_FORM_TENANT: EmbedTenantClientConfig = {
    ...HOUSE_TENANT,
    gateMode: "trial_form",
    attribution: false,
    lockedContact: "trial@example.com",
  };

  /**
   * Node 22 defines its own `localStorage` getter that resolves to undefined
   * without `--localstorage-file`, and it shadows happy-dom's, so a
   * Map-backed global is the only reliable store for the gate helpers.
   */
  function stubLocalStorage() {
    const store = new Map<string, string>();
    vi.stubGlobal("localStorage", {
      getItem: (key: string) => store.get(key) ?? null,
      setItem: (key: string, value: string) => {
        store.set(key, String(value));
      },
      removeItem: (key: string) => {
        store.delete(key);
      },
      clear: () => store.clear(),
      key: (index: number) => Array.from(store.keys())[index] ?? null,
      get length() {
        return store.size;
      },
    });
  }

  beforeEach(() => {
    stubLocalStorage();
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new Error("offline")));
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("shows the free-question notice on mount, with no send and no click", async () => {
    writeTurns(resolveEmbedHost(HOST), EMBED_FREE_TURN_LIMIT);

    const container = document.createElement("div");
    document.body.appendChild(container);
    const root = createRoot(container);
    await act(async () => {
      root.render(
        createElement(EmbedClient, {
          initialTenantCfg: TRIAL_FORM_TENANT,
          initialHost: HOST,
        }),
      );
    });
    try {
      // happy-dom has no parent frame, so the unlocked-channel fallback is the
      // contact/BYOK card — both gate cards open with the same free-turn line,
      // which is the thing that has to be on screen before any interaction.
      expect(container.textContent ?? "").toMatch(
        new RegExp(`used your ${EMBED_FREE_TURN_LIMIT} free questions`, "i"),
      );
    } finally {
      await act(async () => {
        root.unmount();
      });
      container.remove();
    }
  });

  it("leaves the chat open while free turns remain", async () => {
    writeTurns(resolveEmbedHost(HOST), EMBED_FREE_TURN_LIMIT - 1);
    const container = document.createElement("div");
    document.body.appendChild(container);
    const root = createRoot(container);
    await act(async () => {
      root.render(
        createElement(EmbedClient, {
          initialTenantCfg: TRIAL_FORM_TENANT,
          initialHost: HOST,
        }),
      );
    });
    try {
      expect(container.textContent ?? "").not.toMatch(
        new RegExp(`used your ${EMBED_FREE_TURN_LIMIT} free questions`, "i"),
      );
    } finally {
      await act(async () => {
        root.unmount();
      });
      container.remove();
    }
  });

  /**
   * The host can change after mount, and the render that notices it still has
   * the previous host's counter in `gate.turns`. The decision therefore has to
   * be taken per host from storage; a regression to the snapshot would pass
   * every test above and only show up as a composer that gates the wrong host.
   */
  it("decides the restored gate from the host being decided for, not the gate snapshot", () => {
    const code = codeOnly(embedClientSrc);
    expect(code).toMatch(
      /shouldRestoreTrialGateForHost\(forHost, byokIsSet \|\| ungated\)/,
    );
    expect(code).not.toMatch(/shouldRestoreTrialGate\(\{[^}]*turns:\s*gate\.turns/);
    // A key saved after the snapshot lowers the gate; the snapshot itself must
    // not be the only place BYOK is consulted.
    expect(code).toMatch(/restoredGateFor\.active && !byokIsSet && !ungated/);
  });

  /**
   * The warning is wanted on load; the form is not.
   *
   * A gated post is what makes the embedding site cover the iframe with its own
   * `role="dialog" aria-modal="true"` overlay, move focus into it and mark the
   * chat inert. Firing that at mount spends all of it on a visitor who only
   * reloaded a page and asked for nothing — while the notice underneath already
   * carries the whole path. So the restored gate must not announce, and both of
   * its controls must.
   */
  it("warns on load without opening the host form, then opens it from either control", async () => {
    const parentPost = vi.fn();
    // happy-dom reports a document as top-level (`parent === self`), which the
    // client correctly treats as standalone. Give it a parent browsing context
    // so the embedded path — the one with the two controls — is the one tested.
    const parentDescriptor = Object.getOwnPropertyDescriptor(window, "parent");
    Object.defineProperty(window, "parent", {
      configurable: true,
      get: () => ({ postMessage: parentPost }),
    });
    writeTurns(resolveEmbedHost(HOST), EMBED_FREE_TURN_LIMIT);

    const gatedPosts = () =>
      parentPost.mock.calls.filter(
        ([message]) => (message as { type?: string }).type === gatedMessageType(),
      );

    const container = document.createElement("div");
    document.body.appendChild(container);
    const root = createRoot(container);
    try {
      await act(async () => {
        root.render(
          createElement(EmbedClient, {
            initialTenantCfg: TRIAL_FORM_TENANT,
            initialHost: HOST,
          }),
        );
      });

      expect(container.textContent ?? "").toMatch(
        new RegExp(`used your ${EMBED_FREE_TURN_LIMIT} free questions`, "i"),
      );
      expect(gatedPosts()).toHaveLength(0);

      const button = (label: string) =>
        Array.from(container.querySelectorAll("button")).find(
          (el) => (el.textContent ?? "").trim() === label,
        );
      const openControl = button("the trial form");
      const retryControl = button("Retry");
      expect(openControl).toBeTruthy();
      expect(retryControl).toBeTruthy();

      await act(async () => {
        openControl!.click();
      });
      expect(gatedPosts()).toHaveLength(1);
      // The convo context rides along, and the target origin is the tenant —
      // never "*".
      expect(gatedPosts()[0][0]).toMatchObject({ type: gatedMessageType() });
      expect(gatedPosts()[0][1]).toBe(HOST);

      await act(async () => {
        retryControl!.click();
      });
      expect(gatedPosts()).toHaveLength(2);
    } finally {
      await act(async () => {
        root.unmount();
      });
      container.remove();
      if (parentDescriptor) Object.defineProperty(window, "parent", parentDescriptor);
    }
  });

  /**
   * The 8s unanswered-parent wait is a wait for a post. A gate restored on load
   * posts nothing, so the clock must not start: otherwise the "get in touch at"
   * line appears eight seconds after a reload the visitor has not touched, and
   * is already stale by the time they click.
   */
  it("never claims an unanswered parent before the form was actually asked for", async () => {
    const parentPost = vi.fn();
    const parentDescriptor = Object.getOwnPropertyDescriptor(window, "parent");
    Object.defineProperty(window, "parent", {
      configurable: true,
      get: () => ({ postMessage: parentPost }),
    });
    vi.useFakeTimers();
    writeTurns(resolveEmbedHost(HOST), EMBED_FREE_TURN_LIMIT);

    const container = document.createElement("div");
    document.body.appendChild(container);
    const root = createRoot(container);
    const contactLine = () => /get in touch at/i.test(container.textContent ?? "");
    try {
      await act(async () => {
        root.render(
          createElement(EmbedClient, {
            initialTenantCfg: TRIAL_FORM_TENANT,
            initialHost: HOST,
          }),
        );
      });

      await act(async () => {
        await vi.advanceTimersByTimeAsync(PARENT_GATE_TIMEOUT_MS + 500);
      });
      expect(contactLine()).toBe(false);
      expect(
        parentPost.mock.calls.filter(
          ([message]) => (message as { type?: string }).type === gatedMessageType(),
        ),
      ).toHaveLength(0);

      const openControl = Array.from(container.querySelectorAll("button")).find(
        (el) => (el.textContent ?? "").trim() === "the trial form",
      );
      expect(openControl).toBeTruthy();
      await act(async () => {
        openControl!.click();
      });
      await act(async () => {
        await vi.advanceTimersByTimeAsync(PARENT_GATE_TIMEOUT_MS + 500);
      });
      expect(contactLine()).toBe(true);
    } finally {
      await act(async () => {
        root.unmount();
      });
      container.remove();
      vi.useRealTimers();
      if (parentDescriptor) Object.defineProperty(window, "parent", parentDescriptor);
    }
  });
});

/**
 * The gate's postMessage namespace belongs to the embedding site, not to this
 * public repository: hard-coding a client's name here is how the live DEV
 * mismatch happened in the first place. The wire pair is derived from
 * `gate.trialGateNamespace` (deployment config) with the product's own name as
 * the default, in one place, so a deployment can never silently drift again.
 */
describe("the gate namespace comes from deployment config", () => {
  it("derives the namespace from the tenant config and threads it into both directions", () => {
    const code = codeOnly(embedClientSrc);
    expect(code).toMatch(
      /const gateNamespace = tenantCfg\.trialGateNamespace \?\? DEFAULT_GATE_NAMESPACE;/,
    );
    expect(code).toMatch(/buildGatedMessage\([\s\S]{0,160}?gateNamespace,/);
    expect(code).toMatch(/isUnlockedMessage\(event, host, gateNamespace\)/);
    expect(code).toMatch(/\[isTrialForm, host, unlockTrial, gateNamespace\]/);
  });

  it("carries no client brand as the default namespace", () => {
    expect(DEFAULT_GATE_NAMESPACE).toBe("digichat");
  });
});
