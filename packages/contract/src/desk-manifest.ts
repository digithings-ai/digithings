/**
 * Desk manifest contract: the shape of R2's `GET /access/manifest` payload and
 * the one projection a client folds it into a rail with.
 *
 * The server owns visibility. It omits a hidden desk for a caller who may not
 * see it, marks a node `locked` when it is visible but gated, and orders pages
 * and their blocks itself. A client therefore never hard-codes a desk table and
 * never re-orders what it was served: it parses this payload, finds the desk the
 * caller is on, and renders `navFromDesk(desk)`.
 *
 * Two consequences worth stating, because both were bugs before this contract:
 *
 * * a page the API publishes appears in the rail, in API order — `/observability/traces`
 *   sits between `/pipeline` and `/strategies` because R2 puts it there;
 * * a block route is a panel inside a page, never a rail row — `/performance` is a
 *   block, so it never becomes a row.
 *
 * Everything here is pure and dependency-free: no fetch, no React, no globals.
 */

export type Tier = "free" | "brief" | "desk" | "studio" | "enterprise";

/** `granted` = usable; `locked` = visible but gated (the payload carries `reason`). */
export type Access = "granted" | "locked";

/** The caller the manifest was built for. */
export interface Caller {
  tier: Tier;
  groups: string[];
}

export interface BlockEntry {
  id: string;
  route: string;
  access: Access;
  reason?: string;
}

export interface PageEntry {
  path: string;
  label: string;
  status?: "wip" | "soon";
  access: Access;
  reason?: string;
  blocks: BlockEntry[];
}

export interface DeskEntry {
  id: string;
  label: string;
  blurb: string;
  access: Access;
  reason?: string;
  pages: PageEntry[];
}

export interface Manifest {
  caller: Caller;
  desks: DeskEntry[];
}

/** One rail row: a page, as the caller is allowed to see it. */
export interface NavItem {
  path: string;
  label: string;
  status?: "wip" | "soon";
  access: Access;
  reason?: string;
}

const TIERS: readonly Tier[] = ["free", "brief", "desk", "studio", "enterprise"];
const ACCESS: readonly Access[] = ["granted", "locked"];
const STATUSES = ["wip", "soon"] as const;

/** A payload that is not the manifest it claims to be. Never partially render one. */
export class ManifestError extends Error {
  constructor(message: string) {
    super(`manifest: ${message}`);
    this.name = "ManifestError";
  }
}

function record(value: unknown, where: string): Record<string, unknown> {
  if (typeof value !== "object" || value === null || Array.isArray(value)) {
    throw new ManifestError(`${where} must be an object`);
  }
  return value as Record<string, unknown>;
}

function text(value: unknown, where: string): string {
  if (typeof value !== "string" || value.length === 0) {
    throw new ManifestError(`${where} must be a non-empty string`);
  }
  return value;
}

function plainText(value: unknown, where: string): string {
  if (typeof value !== "string") throw new ManifestError(`${where} must be a string`);
  return value;
}

function optionalText(value: unknown, where: string): string | undefined {
  if (value === undefined) return undefined;
  if (typeof value !== "string") throw new ManifestError(`${where} must be a string`);
  return value;
}

function access(value: unknown, where: string): Access {
  if (!ACCESS.includes(value as Access)) {
    throw new ManifestError(`${where} must be granted or locked`);
  }
  return value as Access;
}

function optionalStatus(value: unknown, where: string): "wip" | "soon" | undefined {
  if (value === undefined) return undefined;
  if (value !== STATUSES[0] && value !== STATUSES[1]) {
    throw new ManifestError(`${where} must be wip or soon`);
  }
  return value;
}

function blocks(value: unknown, where: string): BlockEntry[] {
  if (!Array.isArray(value)) throw new ManifestError(`${where} must be a list`);
  return value.map((raw, index) => {
    const at = `${where}[${index}]`;
    const block = record(raw, at);
    return {
      id: text(block.id, `${at}.id`),
      route: text(block.route, `${at}.route`),
      access: access(block.access, `${at}.access`),
      ...(optionalText(block.reason, `${at}.reason`) === undefined
        ? {}
        : { reason: optionalText(block.reason, `${at}.reason`)! }),
    };
  });
}

function pages(value: unknown, where: string): PageEntry[] {
  if (!Array.isArray(value)) throw new ManifestError(`${where} must be a list`);
  return value.map((raw, index) => {
    const at = `${where}[${index}]`;
    const page = record(raw, at);
    const status = optionalStatus(page.status, `${at}.status`);
    const reason = optionalText(page.reason, `${at}.reason`);
    return {
      path: text(page.path, `${at}.path`),
      label: text(page.label, `${at}.label`),
      ...(status === undefined ? {} : { status }),
      access: access(page.access, `${at}.access`),
      ...(reason === undefined ? {} : { reason }),
      blocks: blocks(page.blocks, `${at}.blocks`),
    };
  });
}

/**
 * Validate and copy a `GET /access/manifest` payload.
 *
 * Strict on purpose: a client that renders half a manifest shows a rail that
 * disagrees with what the server granted. Unknown extra fields are dropped, and
 * nothing in the input is mutated.
 */
export function parseManifest(raw: unknown): Manifest {
  const payload = record(raw, "payload");
  const caller = record(payload.caller, "caller");
  if (!TIERS.includes(caller.tier as Tier)) {
    throw new ManifestError("caller.tier is not a known tier");
  }
  if (!Array.isArray(caller.groups) || caller.groups.some((group) => typeof group !== "string")) {
    throw new ManifestError("caller.groups must be a list of strings");
  }
  if (!Array.isArray(payload.desks)) throw new ManifestError("desks must be a list");

  const desks = payload.desks.map((rawDesk, index) => {
    const at = `desks[${index}]`;
    const desk = record(rawDesk, at);
    const reason = optionalText(desk.reason, `${at}.reason`);
    return {
      id: text(desk.id, `${at}.id`),
      label: text(desk.label, `${at}.label`),
      blurb: plainText(desk.blurb, `${at}.blurb`),
      access: access(desk.access, `${at}.access`),
      ...(reason === undefined ? {} : { reason }),
      pages: pages(desk.pages, `${at}.pages`),
    };
  });

  return { caller: { tier: caller.tier as Tier, groups: [...(caller.groups as string[])] }, desks };
}

/** The desk the caller is on, or `undefined` when the API withheld it. */
export function findDesk(manifest: Manifest, id: string): DeskEntry | undefined {
  return manifest.desks.find((desk) => desk.id === id);
}

/**
 * Fold a desk's pages into rail rows.
 *
 * Order is the API's order, blocks are ignored (a block is a panel, not a row),
 * and every item is a fresh object so a renderer cannot mutate the manifest.
 */
export function navFromDesk(desk: DeskEntry): NavItem[] {
  return desk.pages.map((page) => ({
    path: page.path,
    label: page.label,
    ...(page.status === undefined ? {} : { status: page.status }),
    access: page.access,
    ...(page.reason === undefined ? {} : { reason: page.reason }),
  }));
}
