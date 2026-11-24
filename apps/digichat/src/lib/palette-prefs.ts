/**
 * What the command palette is painting, and a deployment's palette default.
 *
 * A stored `dt-palette` is the user's choice and wins. When that key is
 * absent, a deployment palette paints `data-palette` without writing storage
 * and without touching `data-theme` (the dashboard and the theme boot script
 * own the mode).
 */

import {
  DEFAULT_THEME_ATTR,
  PALETTE_IDS,
  PALETTE_STORAGE_KEY,
  THEME_CHANGE_EVENT,
  THEME_STORAGE_KEY,
  applyDocumentTheme,
  isPaletteId,
  readPaintedTheme,
  readThemeState,
  themeColorFor,
  themeCycle,
  type PaletteName,
  type ResolvedTheme,
  type ThemePreference,
  type ThemeState,
} from "@digithings-ai/ui/theme";

/**
 * `/theme light|dark|auto`: change the mode and keep the painted palette. A
 * palette the deployment painted is not the user's choice, so it is not
 * written to `dt-palette` (that would freeze the deployment default).
 */
export function applyThemeModeKeepingPalette(preference: ThemePreference): void {
  const state = readEffectiveThemeState();
  // Store the mode alone first, then paint without persisting: dt-palette is
  // never written here, and the dt-theme-change event the paint dispatches
  // finds the new mode already in storage (ThemeProvider syncs from storage).
  try {
    if (preference === "auto") localStorage.removeItem(THEME_STORAGE_KEY);
    else localStorage.setItem(THEME_STORAGE_KEY, preference);
  } catch {
    /* no storage */
  }
  applyDocumentTheme(preference, state.palette, undefined, { persist: false });
}

/**
 * A valid stored palette choice, or null. An unknown or stale id is not a
 * choice (everywhere else it normalises to "default"), so it does not block
 * the deployment palette. Throws when storage is unreadable.
 */
function storedPaletteChoice(): string | null {
  const raw = localStorage.getItem(PALETTE_STORAGE_KEY)?.trim().toLowerCase() ?? null;
  return raw && (raw === "default" || isPaletteId(raw)) ? raw : null;
}

export function readEffectiveThemeState(): ThemeState {
  const state = readThemeState();
  if (typeof document === "undefined") return state;
  try {
    if (storedPaletteChoice() != null) return state;
  } catch {
    /* storage unreadable: what is painted is the truth */
  }
  return { ...state, palette: readPaintedTheme().palette };
}

/** Paint a deployment palette only when this browser has no palette choice. */
export function applyDeployedPalette(palette: string | null | undefined): void {
  if (typeof document === "undefined") return;
  // A pinned embed owns its document (the pin removes data-palette and sets
  // the embed canvas theme-color); a deployment default must not repaint it.
  if (document.documentElement.getAttribute("data-theme-pin") === "1") return;
  try {
    if (storedPaletteChoice() != null) return;
  } catch {
    /* storage unreadable: no stored choice, so the deployment default paints */
  }
  const id = (palette ?? "").trim().toLowerCase();
  if (!id || id === "default" || !isPaletteId(id)) return;
  const root = document.documentElement;
  root.setAttribute("data-palette", id);
  const resolved = root.getAttribute("data-theme") === "light" ? "light" : "dark";
  const meta = document.querySelector('meta[name="theme-color"]');
  if (meta) meta.setAttribute("content", themeColorFor(id, resolved));
  // Let ThemeProvider re-read the painted palette (it syncs only on this event).
  try {
    window.dispatchEvent(new Event(THEME_CHANGE_EVENT));
  } catch {
    /* ignore */
  }
}

export type DeploymentThemePolicy = {
  /** Configured default mode (`chrome.theme`). */
  defaultMode: ResolvedTheme;
  /** Configured default palette (`chrome.palette`). */
  defaultPalette?: string | null;
  /** Optional allowlist (`chrome.themes`, e.g. `["datatap-light", "datatap-dark"]`). */
  allowedThemes?: readonly string[];
  /**
   * When true, `defaultMode` overrides the OS color scheme if no `dt-theme` is
   * stored. Explicit stored `dt-theme` choices still win.
   */
  fixedDefaultMode?: boolean;
};

export type StoredThemeInput = {
  storedTheme: string | null | undefined;
  storedPalette: string | null | undefined;
  prefersLight: boolean;
};

export type ResolvedDeploymentTheme = {
  mode: ResolvedTheme;
  palette: PaletteName;
  themeColor: string;
};

function parseValidPalette(raw: string | null | undefined): PaletteName | null {
  const id = (raw ?? "").trim().toLowerCase();
  if (!id) return null;
  return id === "default" || isPaletteId(id) ? id : null;
}

function parseAllowedThemeSteps(allowedThemes?: readonly string[]) {
  if (!allowedThemes?.length) return [];
  return themeCycle().filter(({ palette, mode }) =>
    allowedThemes.includes(`${palette}-${mode}`),
  );
}

/**
 * Single validated mode + palette resolution policy shared by the pre-paint
 * `<head>` script and the hydrated shell.
 *
 * - Unknown/stale `dt-palette` values are treated as no stored choice so they
 *   never block the deployment palette.
 * - A stored `"default"` palette is respected when allowed, and falls back to
 *   the deployment palette / allowlist when `"default"` is not allowed.
 * - `themeColor` is always computed from the resolved `(mode, palette)`.
 */
export function resolveDeploymentTheme(
  policy: DeploymentThemePolicy,
  input: StoredThemeInput,
): ResolvedDeploymentTheme {
  const storedMode: ResolvedTheme | null =
    input.storedTheme === "light" || input.storedTheme === "dark"
      ? input.storedTheme
      : null;
  const desiredMode: ResolvedTheme =
    storedMode ??
    (policy.fixedDefaultMode ? policy.defaultMode : input.prefersLight ? "light" : "dark");
  const defaultPalette: PaletteName = parseValidPalette(policy.defaultPalette) ?? "default";
  const storedPalette = parseValidPalette(input.storedPalette);
  const desiredPalette: PaletteName = storedPalette ?? defaultPalette;

  const steps = parseAllowedThemeSteps(policy.allowedThemes);
  let mode: ResolvedTheme = desiredMode;
  let palette: PaletteName = desiredPalette;
  if (steps.length > 0) {
    const pick =
      steps.find((s) => s.mode === desiredMode && s.palette === desiredPalette) ??
      steps.find((s) => s.mode === desiredMode && s.palette === defaultPalette) ??
      steps.find((s) => s.mode === desiredMode) ??
      steps[0];
    mode = pick.mode;
    palette = pick.palette;
  }
  return {
    mode,
    palette,
    themeColor: themeColorFor(palette, mode),
  };
}

/**
 * Build the inline pre-paint `<head>` script implementing the exact same
 * validated allowlist policy as `resolveDeploymentTheme`.
 */
export function buildDeploymentThemeScript(policy: DeploymentThemePolicy): string {
  const defaultPalette: PaletteName = parseValidPalette(policy.defaultPalette) ?? "default";
  const steps = parseAllowedThemeSteps(policy.allowedThemes).map((s) => ({
    m: s.mode,
    p: s.palette,
    c: themeColorFor(s.palette, s.mode),
  }));
  const validPalettes: readonly PaletteName[] = ["default", ...PALETTE_IDS];
  const colors: Record<string, { light: string; dark: string }> = {};
  for (const id of validPalettes) {
    colors[id] = {
      light: themeColorFor(id, "light"),
      dark: themeColorFor(id, "dark"),
    };
  }
  return (
    "(function(){try{" +
    "var e=document.documentElement;" +
    "if(e.getAttribute('data-theme-pin')==='1')return;" +
    "var st=null,sp=null;" +
    "try{st=localStorage.getItem('dt-theme');sp=localStorage.getItem('dt-palette');}catch(x){}" +
    "var pl=false;" +
    "try{pl=typeof matchMedia==='function'&&matchMedia('(prefers-color-scheme: light)').matches;}catch(x){}" +
    "var dm=(st==='light'||st==='dark')?st:" +
    (policy.fixedDefaultMode ? JSON.stringify(policy.defaultMode) : "(pl?'light':'dark')") +
    ";" +
    "var V=" + JSON.stringify(validPalettes) + ";" +
    "var defP=" + JSON.stringify(defaultPalette) + ";" +
    "var rawP=(sp||'').trim().toLowerCase();" +
    "var dp=V.indexOf(rawP)!==-1?rawP:defP;" +
    (steps.length > 0
      ? "var S=" + JSON.stringify(steps) + ";" +
        "var pick=null,i;" +
        "for(i=0;i<S.length;i++){if(S[i].m===dm&&S[i].p===dp){pick=S[i];break;}}" +
        "if(!pick){for(i=0;i<S.length;i++){if(S[i].m===dm&&S[i].p===defP){pick=S[i];break;}}}" +
        "if(!pick){for(i=0;i<S.length;i++){if(S[i].m===dm){pick=S[i];break;}}}" +
        "if(!pick)pick=S[0];" +
        "var t=pick.m,p=pick.p,c=pick.c;"
      : "var C=" + JSON.stringify(colors) + ";" +
        "var t=dm,p=dp,c=C[p][t];") +
    "e.setAttribute('data-theme',t);" +
    "if(p==='default')e.removeAttribute('data-palette');else e.setAttribute('data-palette',p);" +
    "var m=document.querySelector('meta[name=\"theme-color\"]');" +
    "if(!m&&document.head){m=document.createElement('meta');m.setAttribute('name','theme-color');document.head.appendChild(m);}" +
    "if(m)m.setAttribute('content',c);" +
    "}catch(err){}})();"
  );
}

/**
 * Hydrated-shell counterpart to `buildDeploymentThemeScript`: applies the same
 * validated deployment policy without writing `dt-theme` or `dt-palette`.
 */
export function applyDeploymentThemePolicy(policy: DeploymentThemePolicy): void {
  if (typeof document === "undefined") return;
  const root = document.documentElement;
  if (root.getAttribute("data-theme-pin") === "1") return;
  if (policy.fixedDefaultMode) {
    root.setAttribute(DEFAULT_THEME_ATTR, policy.defaultMode);
  } else {
    root.removeAttribute(DEFAULT_THEME_ATTR);
  }
  let storedTheme: string | null = null;
  let storedPalette: string | null = null;
  try {
    storedTheme = localStorage.getItem(THEME_STORAGE_KEY);
    storedPalette = localStorage.getItem(PALETTE_STORAGE_KEY);
  } catch {
    /* storage unreadable */
  }
  let prefersLight = false;
  try {
    prefersLight =
      typeof matchMedia === "function" &&
      matchMedia("(prefers-color-scheme: light)").matches;
  } catch {
    /* ignore */
  }
  const resolved = resolveDeploymentTheme(policy, {
    storedTheme,
    storedPalette,
    prefersLight,
  });
  const painted = readPaintedTheme(document);
  if (painted.resolved === resolved.mode && painted.palette === resolved.palette) {
    let meta = document.querySelector('meta[name="theme-color"]');
    if (!meta && document.head) {
      meta = document.createElement("meta");
      meta.setAttribute("name", "theme-color");
      document.head.appendChild(meta);
    }
    if (meta && meta.getAttribute("content") !== resolved.themeColor) {
      meta.setAttribute("content", resolved.themeColor);
    }
    return;
  }
  applyDocumentTheme(resolved.mode, resolved.palette, document, { persist: false });
}
