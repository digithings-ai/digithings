// digidev dashboard — L1 shell behaviour. Source of the two inline scripts
// in shell.html (single file, 0 requests, design-spec 11):
//   - the "head" section runs pre-paint and applies ?theme= (or the
//     prefers-color-scheme default) before first paint,
//   - the "body" section wires the key dispatcher, popovers and nav links.
// The L1 build inlines these sections verbatim (types stripped); the
// consistency test in shell.test.ts regenerates and compares them, so this
// file stays canonical. Do not edit shell.html's script blocks by hand.
//
// Theme state lives in the URL only (?theme=<id>, design-spec D1): nothing
// is stored. The 64-mode table ships inline as #palette-data, generated
// from theme/themes.generated.json (L0).

// ===== inline: head =====
const PAL = JSON.parse(document.getElementById('palette-data')!.textContent ?? '{"t":{},"n":{}}');
const THEME_IDS: string[] = Object.keys(PAL.t);
const TOKEN_KEYS = ['bg', 'surface', 'surface-2', 'hair', 'edge', 'ink', 'soft', 'mute', 'accent', 'accent-text', 'on-accent', 'ok', 'warn', 'info', 'danger'];
let cur = '';

function defaultTheme(): string {
  return matchMedia('(prefers-color-scheme: light)').matches ? 'default-light' : 'default-dark';
}
function themeLabel(id: string): string {
  return id.replace(/-(dark|light)$/, ' · $1');
}
// WCAG 2 relative luminance and contrast, for the popover's ratio line.
function lum(hex: string): number {
  const c = hex.replace('#', '');
  const v = [0, 2, 4].map((i) => {
    const x = parseInt(c.slice(i, i + 2), 16) / 255;
    return x <= 0.03928 ? x / 12.92 : Math.pow((x + 0.055) / 1.055, 2.4);
  });
  return 0.2126 * v[0] + 0.7152 * v[1] + 0.0722 * v[2];
}
function ratio(a: string, b: string): number {
  const l1 = lum(a);
  const l2 = lum(b);
  return (Math.max(l1, l2) + 0.05) / (Math.min(l1, l2) + 0.05);
}
// A theme change sets the 15 custom properties on <html>; nothing else moves.
function applyTheme(id: string, quiet: boolean): void {
  if (!PAL.t[id]) id = defaultTheme();
  const hex = PAL.t[id].match(/.{6}/g) as string[];
  const s = document.documentElement.style;
  TOKEN_KEYS.forEach((k, i) => s.setProperty('--' + k, '#' + hex[i]));
  s.colorScheme = id.endsWith('-light') ? 'light' : 'dark';
  document.documentElement.dataset.theme = cur = id;
  if (!quiet) {
    try {
      const u = new URL(location.href);
      u.searchParams.set('theme', id);
      history.replaceState(null, '', u);
    } catch {
      // file:// may refuse replaceState; the nav links still carry the theme.
    }
    syncNav();
    refreshThemeUi();
  }
}
// Every nav link keeps the current theme in its ?theme= parameter.
function syncNav(): void {
  document.querySelectorAll('a[data-nav]').forEach((l) => {
    const h = new URL(l.getAttribute('href') ?? '', location.href);
    h.searchParams.set('theme', cur);
    l.setAttribute('href', h.pathname.split('/').pop() + h.search + h.hash);
  });
}
function refreshThemeUi(): void {
  const name = document.getElementById('tname');
  if (name) name.textContent = themeLabel(cur);
  const info = document.getElementById('tinfo');
  if (info) {
    const hex = PAL.t[cur].match(/.{6}/g) as string[];
    const r = ratio('#' + hex[5], '#' + hex[1]).toFixed(1); // ink on surface
    const n = PAL.n[cur] ?? 0;
    info.textContent = themeLabel(cur) + ' — body text ' + r + ':1 (AA needs 4.5)' + (n ? ', ' + n + ' tokens nudged to pass' : ', no tokens nudged');
  }
}
function cycleTheme(dir: number): void {
  applyTheme(THEME_IDS[(THEME_IDS.indexOf(cur) + dir + THEME_IDS.length) % THEME_IDS.length], false);
}
// Pre-paint: URL wins, then the OS scheme. Quiet — the body section syncs
// the nav links and the theme UI once the DOM exists.
applyTheme(new URLSearchParams(location.search).get('theme') ?? defaultTheme(), true);

// ===== inline: body =====
const themesPop = document.getElementById('themes')!;
const helpPop = document.getElementById('help')!;
const keys = createKeyDispatcher();
function navigate(page: string): void {
  const u = new URL(page, location.href);
  u.searchParams.set('theme', cur);
  location.href = u.pathname.split('/').pop() + u.search + u.hash;
}
keys.register('page:board', () => navigate('board.html'));
keys.register('page:lane', () => navigate('lane.html'));
keys.register('page:open-items', () => navigate('open-items.html'));
keys.register('theme:open', () => themesPop.togglePopover());
keys.register('theme:next', () => cycleTheme(1));
keys.register('help:toggle', () => helpPop.togglePopover());
document.addEventListener('keydown', (e) => keys.handle(e));
// Page leaves register their own actions here: card:next/prev (L4, L7),
// lane:prev/next (L6), filter:awaiting and search:focus (L4). The palette
// grid (L8) fills #themes and keeps its arrow keys inside the popover.
(window as any).digidevKeys = keys;
syncNav();
refreshThemeUi();