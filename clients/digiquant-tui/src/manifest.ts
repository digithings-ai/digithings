/**
 * Live access manifest for the digiquant terminal rail.
 *
 * The server owns visibility (`GET /access/manifest`). This module fetches that
 * payload, parses it through the shared contract, and folds one desk into the
 * terminal's RailRow shapes. There is no hard-coded desk table here.
 */

import {
  findDesk,
  navFromDesk,
  parseManifest,
  type DeskEntry,
  type Manifest,
  type NavItem,
} from "../../../packages/contract/src/desk-manifest";
import type { RailRow } from "./rail";

/** Closed set of load failures. Reasons never include parser text or body bytes. */
export type ManifestFailCategory =
  | "unreachable"
  | "timeout"
  | "invalid_response"
  | "server_error"
  | "no_desks";

export const MANIFEST_FAIL_REASON: Record<ManifestFailCategory, string> = {
  unreachable: "The access manifest could not be reached.",
  timeout: "The access manifest timed out.",
  invalid_response: "The access manifest response was invalid.",
  server_error: "The access manifest failed.",
  no_desks: "The access manifest has no desks.",
};

/** The same bounded message the panes read from an error envelope. */
const SERVER_ERROR_BASE = "The access manifest failed";

function errorMessage(body: unknown): string {
  if (!body || typeof body !== "object") return "";
  const message = (body as { error?: { message?: unknown } }).error?.message;
  return typeof message === "string" ? message.slice(0, 80) : "";
}

const DEFAULT_TIMEOUT_MS = 5_000;

/** Injectable fetch: only the call shape loadManifest needs (no `preconnect`). */
export type ManifestFetch = (
  input: string,
  init?: { signal?: AbortSignal },
) => Promise<Response>;

export type LoadManifestOptions = {
  apiBase: string;
  fetch?: ManifestFetch;
  timeoutMs?: number;
};

export type LoadManifestResult =
  | { ok: true; manifest: Manifest }
  | { ok: false; category: ManifestFailCategory; reason: string };

function fail(category: ManifestFailCategory): LoadManifestResult {
  return { ok: false, category, reason: MANIFEST_FAIL_REASON[category] };
}

function categoryFromError(error: unknown): ManifestFailCategory {
  if (error instanceof Error) {
    if (error.name === "AbortError" || /aborted|timed out|timeout/i.test(error.message)) {
      return "timeout";
    }
  }
  return "unreachable";
}

/**
 * Fetch and parse `GET {apiBase}/access/manifest`.
 *
 * Failures return a closed category and its fixed sentence — never a stack,
 * parser message, HTTP body, or `error.message`.
 */
export async function loadManifest(options: LoadManifestOptions): Promise<LoadManifestResult> {
  const base = options.apiBase.replace(/\/+$/, "");
  const timeoutMs = options.timeoutMs ?? DEFAULT_TIMEOUT_MS;
  const fetchImpl = options.fetch ?? globalThis.fetch;
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);

  try {
    const response = await fetchImpl(`${base}/access/manifest`, { signal: controller.signal });
    if (!response.ok) {
      // A 5xx is an outage, not a bad response: the rail must say the same
      // bounded truth as the panes. 4xx and malformed bodies stay "invalid".
      if (response.status >= 500) {
        let body: unknown = null;
        try {
          body = await response.json();
        } catch {
          // No error envelope: the status alone is still the honest label.
        }
        const why = errorMessage(body);
        return {
          ok: false,
          category: "server_error",
          reason: `${SERVER_ERROR_BASE} (${response.status})${why ? `: ${why}` : ""}`,
        };
      }
      return fail("invalid_response");
    }
    let raw: unknown;
    try {
      raw = await response.json();
    } catch {
      return fail("invalid_response");
    }
    let manifest: Manifest;
    try {
      manifest = parseManifest(raw);
    } catch {
      return fail("invalid_response");
    }
    if (manifest.desks.length === 0) {
      return fail("no_desks");
    }
    return { ok: true, manifest };
  } catch (error) {
    return fail(categoryFromError(error));
  } finally {
    clearTimeout(timer);
  }
}

/** The desk the caller is on, or undefined when the API withheld it. */
export function deskFor(manifest: Manifest, id: string): DeskEntry | undefined {
  return findDesk(manifest, id);
}

function isFxPath(path: string): boolean {
  return path === "/fx" || path.startsWith("/fx/");
}

/** "Requires the <group> group" → tag. "Requires brief" → "brief". */
function lockTag(reason?: string): string {
  const match = reason?.match(/^Requires (?:the |a |an )?(\S+)/i);
  const tag = match?.[1]?.replace(/[.,;:]+$/, "").toLowerCase();
  return tag || "locked";
}

function parentOf(path: string): string {
  const index = path.lastIndexOf("/");
  return index > 0 ? path.slice(0, index) : "";
}

/**
 * Fold contract nav items into rail rows in API order.
 *
 * A child keeps depth 1 where the API placed it. Folder marks and section
 * titles do not pull children ahead of later siblings.
 */
function foldRows(items: NavItem[]): RailRow[] {
  const pages = items.filter((item) => !isFxPath(item.path));
  const paths = new Set(pages.map((page) => page.path));
  const hasChild = (path: string) => pages.some((page) => parentOf(page.path) === path);
  const rows: RailRow[] = [];
  let lastTitle: string | null = null;

  for (const page of pages) {
    const parent = parentOf(page.path);
    const child = Boolean(parent && paths.has(parent));
    if (!child) {
      const segments = page.path.split("/").filter(Boolean);
      const title = segments.length >= 2 ? segments[0]! : null;
      if (title !== null && title !== lastTitle) {
        rows.push({ kind: "title", text: title });
      }
      lastTitle = title;
    }

    rows.push({
      kind: "page",
      path: page.path,
      label: page.label,
      depth: child ? 1 : 0,
      folder: !child && hasChild(page.path),
      ...(page.access === "locked"
        ? { tag: lockTag(page.reason) }
        : page.status
          ? { tag: page.status }
          : {}),
    });
  }
  return rows;
}

/** Folder rows in API order. `/fx` paths are filtered by path only. */
export function railRows(manifest: Manifest, id: string): RailRow[] {
  const desk = findDesk(manifest, id);
  if (!desk) return [];
  return foldRows(navFromDesk(desk));
}

export function railPaths(manifest: Manifest, id: string): string[] {
  return railRows(manifest, id).flatMap((row) => (row.kind === "page" ? [row.path] : []));
}

export function deskLabel(manifest: Manifest, id: string): string {
  return findDesk(manifest, id)?.label ?? id;
}

export function deskForPath(manifest: Manifest, path: string): string | null {
  for (const desk of manifest.desks) {
    if (desk.pages.some((page) => page.path === path && !isFxPath(page.path))) return desk.id;
  }
  return null;
}
