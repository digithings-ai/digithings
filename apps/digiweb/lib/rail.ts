/**
 * Per-surface orientation: the sections a reference page carries. The 240px
 * rail reads this map, and so does the mobile Sheet, so the rail never holds a
 * link the sheet cannot reach once the rail folds away below 1080px.
 */

export type RailSection = {
  id: string;
  label: string;
};

export const RAIL_SECTIONS: Readonly<Record<string, readonly RailSection[]>> = {
  "/foundations": [
    { id: "palette", label: "palette roles" },
    { id: "type", label: "type ladder" },
    { id: "rules", label: "rules" },
  ],
  "/components": [
    { id: "proof", label: "proof" },
    { id: "primitives", label: "primitives" },
    { id: "modules", label: "modules" },
  ],
  "/rtl": [{ id: "proof", label: "direction proof" }],
};

export function railSectionsFor(pathname: string): readonly RailSection[] {
  if (RAIL_SECTIONS[pathname]) return RAIL_SECTIONS[pathname];
  const base = Object.keys(RAIL_SECTIONS)
    .filter((route) => pathname.startsWith(`${route}/`))
    .sort((a, b) => b.length - a.length)[0];
  return base ? RAIL_SECTIONS[base] : [];
}
