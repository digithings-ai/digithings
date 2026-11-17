import type { Manifest } from "../../../packages/contract/src/desk-manifest";
import { deskForPath, railRows } from "./manifest";
import type { RailRow } from "./rail";

/** How many path matches the web desk shows at once. */
export const COMMAND_LIMIT = 8;

export type DeskChoice = { id: string; label: string; blurb: string };

export type CommandHit = { path: string; label: string; desk: string };

/** Invite-only copy the public tree must not surface in the command UI. */
const INVITE_TEXT = /fx hub/i;

function inviteText(value: string): boolean {
  return INVITE_TEXT.test(value);
}

function isFxPath(path: string): boolean {
  return path === "/fx" || path.startsWith("/fx/");
}

/** A desk whose pages are only invite `/fx` routes is not on the public terminal. */
export function isPublicDesk(desk: { id: string; label: string; blurb: string; pages: { path: string }[] }): boolean {
  if (desk.id === "fx") return false;
  if (inviteText(desk.label) || inviteText(desk.blurb)) return false;
  if (desk.pages.length > 0 && desk.pages.every((page) => isFxPath(page.path))) return false;
  return true;
}

/** Invite pages stay out of the public page list, whatever desk currently owns them. */
export function isPublicPage(path: string, label = ""): boolean {
  if (isFxPath(path)) return false;
  if (inviteText(path) || inviteText(label)) return false;
  return true;
}

/** Desks the live manifest served, minus invite-only FX. */
export function deskChoices(manifest: Manifest): DeskChoice[] {
  return manifest.desks
    .filter((desk) => isPublicDesk(desk))
    .map((desk) => ({
      id: desk.id,
      label: desk.label,
      blurb: desk.blurb,
    }));
}

export function deskIndex(manifest: Manifest, id: string): number {
  const index = deskChoices(manifest).findIndex((desk) => desk.id === id);
  return index < 0 ? 0 : index;
}

/** Next public desk. An invite id stays on the public desk. */
export function nextDesk(manifest: Manifest, id: string): string {
  const choices = deskChoices(manifest);
  const first = choices[0]?.id ?? "baseline";
  if (choices.length === 0) return first;
  const index = choices.findIndex((desk) => desk.id === id);
  if (index < 0) return first;
  return choices[(index + 1) % choices.length]?.id ?? first;
}

function withoutEmptyTitles(rows: RailRow[]): RailRow[] {
  return rows.filter((row, index) => {
    if (row.kind !== "title") return true;
    return rows[index + 1]?.kind === "page";
  });
}

/** The public web rail: same pages, order, and labels, without invite rows. */
export function publicRailRows(manifest: Manifest, id: string): RailRow[] {
  const choices = deskChoices(manifest);
  const desk = choices.find((item) => item.id === id) ?? choices[0];
  if (!desk) return [];
  const rows = railRows(manifest, desk.id).flatMap((row) => {
    if (row.kind === "title") return inviteText(row.text) ? [] : [row];
    if (!isPublicPage(row.path, row.label)) return [];
    if (row.tag && inviteText(row.tag)) return [];
    return [row];
  });
  return withoutEmptyTitles(rows);
}

export function publicRailPaths(manifest: Manifest, id: string): string[] {
  return publicRailRows(manifest, id).flatMap((row) => (row.kind === "page" ? [row.path] : []));
}

/** Rail pages for the public desk. An invite desk id still returns that public list. */
export function commandPages(manifest: Manifest, activeDesk: string): CommandHit[] {
  const ids = deskChoices(manifest).map((desk) => desk.id);
  const ordered = ids.includes(activeDesk) ? [activeDesk, ...ids.filter((id) => id !== activeDesk)] : ids;
  const hits: CommandHit[] = [];
  const seen = new Set<string>();
  for (const id of ordered) {
    for (const row of publicRailRows(manifest, id)) {
      if (row.kind !== "page" || seen.has(row.path)) continue;
      seen.add(row.path);
      hits.push({ path: row.path, label: row.label, desk: id });
    }
  }
  return hits;
}

/** Case-insensitive match on the public rail path, its label, or the web desk href. */
export function searchCommandPages(manifest: Manifest, query: string, activeDesk: string): CommandHit[] {
  const trimmed = query.trim().toLowerCase();
  const needle = trimmed.replace(/^\//, "").replace(/^app\/?/, "");
  const all = commandPages(manifest, activeDesk);
  if (!needle) return all;
  return all.filter((page) => {
    const path = page.path.toLowerCase();
    const href = `/app${path}/`.toLowerCase();
    const label = page.label.toLowerCase();
    return path.replace(/^\//, "").includes(needle) || label.includes(needle) || href.includes(trimmed);
  });
}

/** Owning public desk for a path, or null when the manifest has none. */
export function publicDeskForPath(manifest: Manifest, path: string): string | null {
  if (!isPublicPage(path)) return null;
  const owner = deskForPath(manifest, path);
  if (!owner) return null;
  return deskChoices(manifest).some((desk) => desk.id === owner) ? owner : null;
}
