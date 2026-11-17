/**
 * Rail grouping for manifest desks — copied from
 * `digiquant-web/components/desk/desk-manifest.ts` @ a5131a4bf0 (pre-R0 split).
 *
 * Differs from `@digiquant-io/contract/desk-manifest` `navFromDesk`, which returns a flat page
 * list for API-order rails. The terminal folds pages into folder groups like the web sidebar.
 */

export type Access = "granted" | "locked";

export type ManifestPage = {
  path: string;
  label: string;
  status?: "wip" | "soon";
  access: Access;
  reason?: string;
};

export type ManifestDesk = {
  id: string;
  label: string;
  blurb: string;
  access: Access;
  reason?: string;
  pages: ManifestPage[];
};

export type NavNode = {
  path: string;
  label: string;
  status?: "wip" | "soon";
  lock?: string;
  children?: NavNode[];
};

export type NavGroup = { title: string | null; items: NavNode[] };

/** "Requires the <group> group" → tag. "Requires brief" → "brief". */
export function lockTag(reason?: string): string {
  const match = reason?.match(/^Requires (?:the |a |an )?(\S+)/i);
  const tag = match?.[1].replace(/[.,;:]+$/, "").toLowerCase();
  return tag || "locked";
}

/**
 * Desk pages → folder groups. A page is a child when its parent path is also
 * a page; otherwise it is top-level, grouped under its first segment when it
 * has two (`/tools/vela` → "tools").
 */
export function navFromDesk(desk: ManifestDesk): NavGroup[] {
  const pages = desk.pages;
  const paths = new Set(pages.map((page) => page.path));
  const node = (page: ManifestPage): NavNode => ({
    path: page.path,
    label: page.label,
    status: page.status,
    lock: page.access === "locked" ? lockTag(page.reason) : undefined,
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
    const title = seg.length >= 2 ? seg[0] : null;
    const last = groups[groups.length - 1];
    if (last && last.title === title) last.items.push(item);
    else groups.push({ title, items: [item] });
  }
  return groups;
}