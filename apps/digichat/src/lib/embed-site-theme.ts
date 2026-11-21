/**
 * Pre-paint scripts for the embed document.
 *
 * Every string here is a constant built from the palette registry and the
 * light/dark literal. Nothing from the request is concatenated in. The
 * scripts read `location` and `window.top` themselves.
 *
 * They run as classic global scripts, where `top` is the browser's read-only
 * `window.top`: a `var top` there neither shadows nor assigns, so every
 * iframe would read as top-level. Never name a script variable `top`.
 */
import { PALETTE_IDS } from "@digithings-ai/ui/theme";

const THEME_LOCK = "/[?&]theme=(?:light|dark)(?:&|$)/";

/**
 * A top-level chat with no `?theme=` follows the site (`dt-theme` /
 * `dt-palette` already painted by `themeInitScript`). An iframe, or a URL
 * that names a theme, keeps the tenant/parent pin.
 */
export function embedDocumentFollowsSiteTheme(topLevel: boolean, search: string): boolean {
  return topLevel && !new RegExp(THEME_LOCK.slice(1, -1)).test(search);
}

const CANVAS: Record<"light" | "dark", string> = {
  light: "#f1f0eb", // canon-allow: browser theme-color meta for the pinned embed canvas, same pair as embed-theme-messages.ts
  dark: "#121417", // canon-allow: browser theme-color meta for the pinned embed canvas, same pair as embed-theme-messages.ts
};

/** Pin script for one mode. The other branch leaves the site paint alone. */
export function themePinScript(theme: "dark" | "light"): string {
  const other = theme === "light" ? "dark" : "light";
  const color = CANVAS[theme];
  return (
    "try{var tl=false;try{tl=window.top===window}catch(e){}" +
    `var locked=${THEME_LOCK}.test(location.search);var e=document.documentElement;` +
    "if(tl&&!locked){e.setAttribute('data-site-theme','1');e.removeAttribute('data-theme-pin')}" +
    `else{e.setAttribute('data-theme','${theme}');e.setAttribute('data-theme-pin','1');` +
    "e.removeAttribute('data-palette');e.removeAttribute('data-site-theme');" +
    `e.classList.add('${theme}');e.classList.remove('${other}');` +
    "var m=document.querySelector('meta[name=theme-color]');if(!m){m=document.createElement('meta');" +
    "m.setAttribute('name','theme-color');document.head.appendChild(m)}" +
    `m.setAttribute('content','${color}')}}catch(t){}`
  );
}

/**
 * When the document is pinned, adopt an allowlisted `?palette=` before paint,
 * else a server-validated tenant default (allowlisted id only, never raw request data).
 */
export function embedPalettePinScript(tenantPalette: string | null = null): string {
  const ids = JSON.stringify(PALETTE_IDS);
  const tenant =
    tenantPalette && (PALETTE_IDS as readonly string[]).includes(tenantPalette)
      ? JSON.stringify(tenantPalette)
      : "null";
  return (
    "try{var e=document.documentElement;if(e.getAttribute('data-theme-pin')!=='1'){/* site-owned */}" +
    "else{var ok=" +
    ids +
    ";var p=new URLSearchParams(location.search).get('palette');" +
    "if(p){p=p.toLowerCase();if(ok.indexOf(p)!==-1)e.setAttribute('data-palette',p)}" +
    `else{var t=${tenant};if(t&&ok.indexOf(t)!==-1)e.setAttribute('data-palette',t)}}}catch(err){}`
  );
}

/** Rails on a top-level chat document. An iframe keeps the parent's rails. */
export const SITE_RAILS_SCRIPT =
  "try{var tl=false;try{tl=window.top===window}catch(e){}document.documentElement.setAttribute('data-site-rails',tl?'1':'0')}catch(e){}";

/** Beats the embed's per-mode canvas hex when the document follows the site. */
export const SITE_EMBED_CANVAS_CSS =
  ':root[data-site-theme="1"][data-theme="dark"],:root[data-site-theme="1"][data-theme="light"]{--embed-canvas:var(--bg)}';
