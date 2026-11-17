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

/** Shown when the rail cannot load. Plain sentence, no em dash. */
export const MANIFEST_UNAVAILABLE =
  "The API did not answer. The rail stays empty until it does.";

const DEFAULT_TIMEOUT_MS = 5_000;
const REASON_LIMIT = 120;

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
  | { ok: false; reason: string };

function boundReason(raw: string): string {
  const first = raw.replace(/\s+/g, " ").trim().split("\n")[0] ?? "unavailable";
  const cleaned = first.replace(/\s+at\s+\S+.*/g, "").trim();
  const text = cleaned.length > 0 ? cleaned : "unavailable";
  return text.length <= REASON_LIMIT ? text : `${text.slice(0, REASON_LIMIT - 1)}…`;
}

function reasonFromError(error: unknown): string {
  if (error instanceof Error) {
    if (error.name === "AbortError" || /aborted|timed out|timeout/i.test(error.message)) {
      return boundReason("timed out waiting for the access manifest");
    }
    return boundReason(error.message || error.name || "request failed");
  }
  return boundReason(String(error));
}

/**
 * Fetch and parse `GET {apiBase}/access/manifest`.
 *
 * Failures (network, timeout, non-OK HTTP, malformed JSON, empty desks) return
 * `{ ok: false, reason }` with a short, bounded reason — never a stack or body.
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
      return { ok: false, reason: boundReason(`access manifest HTTP ${response.status}`) };
    }
    let raw: unknown;
    try {
      raw = await response.json();
    } catch (error) {
      return { ok: false, reason: reasonFromError(error) };
    }
    let manifest: Manifest;
    try {
      manifest = parseManifest(raw);
    } catch (error) {
      return { ok: false, reason: reasonFromError(error) };
    }
    if (manifest.desks.length === 0) {
      return { ok: false, reason: boundReason("access manifest has no desks") };
    }
    return { ok: true, manifest };
  } catch (error) {
    return { ok: false, reason: reasonFromError(error) };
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

type NavNode = {
  path: string;
  label: string;
  status?: "wip" | "soon";
  lock?: string;
  children?: NavNode[];
};

type NavGroup = { title: string | null; items: NavNode[] };

/**
 * Fold contract nav items into the terminal's folder groups (web sidebar shape).
 * Blocks never appear: `navFromDesk` already dropped them.
 */
function foldGroups(items: NavItem[]): NavGroup[] {
  const pages = items.filter((item) => !isFxPath(item.path));
  const paths = new Set(pages.map((page) => page.path));
  const node = (page: NavItem): NavNode => ({
    path: page.path,
    label: page.label,
    ...(page.status ? { status: page.status } : {}),
    ...(page.access === "locked" ? { lock: lockTag(page.reason) } : {}),
  });
  const parentOf = (path: string) => path.slice(0, path.lastIndexOf("/"));
  const tops: NavNode[] = [];
  for (const page of pages) {
    const parent = parentOf(page.path);
    if (parent && paths.has(parent)) continue;
    const item = node(page);
    const kids = pages.filter((child) => parentOf(child.path) === page.path).map(node);
    if (kids.length) item.children = kids;
    tops.push(item);
  }
  const groups: NavGroup[] = [];
  for (const item of tops) {
    const seg = item.path.split("/").filter(Boolean);
    const title = seg.length >= 2 ? seg[0]! : null;
    const last = groups[groups.length - 1];
    if (last && last.title === title) last.items.push(item);
    else groups.push({ title, items: [item] });
  }
  return groups;
}

/** Folder rows in API order. `/fx` paths are filtered by path only. */
export function railRows(manifest: Manifest, id: string): RailRow[] {
  const desk = findDesk(manifest, id);
  if (!desk) return [];
  const rows: RailRow[] = [];
  for (const group of foldGroups(navFromDesk(desk))) {
    if (group.title) rows.push({ kind: "title", text: group.title });
    for (const item of group.items) {
      const kids = item.children ?? [];
      rows.push({
        kind: "page",
        path: item.path,
        label: item.label,
        depth: 0,
        folder: kids.length > 0,
        ...(item.lock ? { tag: item.lock } : item.status ? { tag: item.status } : {}),
      });
      for (const child of kids) {
        rows.push({
          kind: "page",
          path: child.path,
          label: child.label,
          depth: 1,
          folder: false,
          ...(child.lock ? { tag: child.lock } : child.status ? { tag: child.status } : {}),
        });
      }
    }
  }
  return rows;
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
