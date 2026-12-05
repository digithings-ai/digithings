/**
 * Shared loading-asset wiring. The asset is hosted by the deployment, never
 * shipped in this image; the renderer only chooses which theme fragment to
 * put on its HTTPS URL. Reduced motion is the asset's own CSS contract, so the
 * renderer adds no motion of its own.
 */

import { p } from "./base-path";

export type BootAssetTheme = "light" | "dark";

/**
 * Page marks are baked per painted surface; the browser tab keeps its
 * adaptive favicon. A hosted mark stays absolute, a legacy local icon keeps
 * the app base path.
 */
export function resolveMarkSrc(
  urls: { favicon?: string; markLight?: string; markDark?: string } | undefined,
  theme: BootAssetTheme,
): string | undefined {
  const chosen =
    theme === "dark"
      ? (urls?.markDark ?? urls?.markLight ?? urls?.favicon)
      : (urls?.markLight ?? urls?.favicon);
  if (!chosen) return undefined;
  return chosen.startsWith("https://") ? chosen : p(chosen);
}

/** Replace any stale fragment with the painted surface's fragment. */
export function bootAssetSrc(url: string, theme: BootAssetTheme): string {
  const base = url.split("#", 1)[0];
  return `${base}#${theme}`;
}
