// L0: build the 64-mode palette table from the two palette sources, apply the
// design-spec 8.2 contrast floor, and emit the table plus its evidence page.
//
//   node digidev/dashboard/theme/palettes.build.mjs
//
// Sources (read-only, never edited here), resolved in this order:
//   1. --registry / --tokens flags
//   2. DIGIDEV_PALETTE_REGISTRY / DIGIDEV_DESIGN_TOKENS environment variables
//   3. paths relative to the digithings repo root found from this file:
//        <root>/../digiquant-web/packages/ui/src/theme/palette-registry.ts
//          32 palettes, 10 tokens (sibling checkout)
//        <root>/packages/ui/design/tokens.css
//          `default` theme + status family
// When a source cannot be resolved the build refuses with the path it tried;
// nothing machine-specific is baked in.
//
// Flags: --registry <file>  --tokens <file>  --out <file>  --html <file>
//
// The build refuses to run when the registry's palette count no longer matches
// the count the shipped table was derived from: a changed count means the
// resolved values in design-spec Appendix A are stale and must be re-derived
// before anything is emitted.
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { spawnSync } from 'node:child_process';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const DEFAULT_OUT = path.join(HERE, 'themes.generated.json');
const DEFAULT_HTML = path.join(path.dirname(HERE), 'docs', 'l0-palette.html');

// The digithings repo root is the nearest ancestor of this file that contains
// digidev/dashboard/theme — true for the main clone and for any worktree.
function findRepoRoot() {
  let dir = HERE;
  for (;;) {
    if (fs.existsSync(path.join(dir, 'digidev', 'dashboard', 'theme'))) return dir;
    const up = path.dirname(dir);
    if (up === dir) return null;
    dir = up;
  }
}

// Candidate digithings roots, in resolution order. The worktree root (from
// findRepoRoot) is first; then the main checkout behind it, discovered via
// `git rev-parse --git-common-dir` (its parent), so a sibling digiquant-web
// checkout beside the main clone is found from inside a worktree.
function gitOutput(args) {
  try {
    const r = spawnSync('git', args, { cwd: HERE, encoding: 'utf8' });
    if (r.status !== 0) return null;
    const out = (r.stdout || '').trim();
    return out || null;
  } catch {
    return null;
  }
}

function candidateRoots() {
  const roots = [];
  const add = (r) => {
    if (r && !roots.includes(r)) roots.push(r);
  };
  add(findRepoRoot());
  const commonDir = gitOutput(['rev-parse', '--git-common-dir']);
  if (commonDir) {
    const abs = path.resolve(HERE, commonDir);
    add(path.dirname(abs));
  }
  const toplevel = gitOutput(['rev-parse', '--show-toplevel']);
  if (toplevel) add(path.resolve(toplevel));
  return roots;
}
const REPO_ROOTS = candidateRoots();
const REPO_ROOT = REPO_ROOTS[0] ?? null;

// Resolve the two palette sources: environment first, then repo-root-relative
// paths (the registry lives in the sibling digiquant-web checkout). A source
// that does not exist resolves to null; callers refuse or skip with the
// candidate path named. There is no machine-specific default.
export function resolveSources() {
  const pick = (envValue, relative, rootRelative = false) => {
    if (envValue) return envValue;
    for (const root of REPO_ROOTS) {
      const candidate = path.join(root, ...relative);
      if (fs.existsSync(candidate)) return candidate;
    }
    // Fall back to the first root's candidate path so callers can name it.
    const base = REPO_ROOTS[0] ?? null;
    return base ? path.join(base, ...relative) : null;
  };
  const registryPath = pick(process.env.DIGIDEV_PALETTE_REGISTRY, [
    '..', 'digiquant-web', 'packages', 'ui', 'src', 'theme', 'palette-registry.ts',
  ]);
  const tokensPath = pick(process.env.DIGIDEV_DESIGN_TOKENS, [
    'packages', 'ui', 'design', 'tokens.css',
  ]);
  return {
    registry: registryPath && fs.existsSync(registryPath) ? registryPath : null,
    tokens: tokensPath && fs.existsSync(tokensPath) ? tokensPath : null,
    registryPath,
    tokensPath,
  };
}

// Recorded alongside design-spec Appendix A (33 palettes = default + these 32).
export const RECORDED_REGISTRY_PALETTES = 32;
export const TEXT_FLOOR = 4.6; // AA is 4.5; the 0.1 margin absorbs rounding
export const FILL_FLOOR = 3.1;

// --- colour maths (WCAG 2 relative luminance) -----------------------------
const rgb = (hex) => {
  const n = parseInt(hex.slice(1), 16);
  return [(n >> 16) & 255, (n >> 8) & 255, n & 255];
};
const toHex = (a) =>
  '#' +
  a
    .map((v) => Math.round(Math.max(0, Math.min(255, v))).toString(16).padStart(2, '0'))
    .join('');
export const mix = (a, b, t) => {
  const A = rgb(a);
  const B = rgb(b);
  return toHex(A.map((v, i) => v * (1 - t) + B[i] * t));
};
const lum = (hex) => {
  const [r, g, b] = rgb(hex).map((v) => {
    v /= 255;
    return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4;
  });
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
};
export const ratio = (a, b) => {
  const l1 = lum(a);
  const l2 = lum(b);
  return (Math.max(l1, l2) + 0.05) / (Math.min(l1, l2) + 0.05);
};
const minRatio = (fg, grounds) => Math.min(...grounds.map((g) => ratio(fg, g)));
const n1 = (v) => v.toFixed(1);
const n2 = (v) => v.toFixed(2);

// Move fg toward the high-contrast pole in 4 percent steps until it clears min
// against every ground listed.
function ensure(fg, grounds, min, pole) {
  let c = fg;
  let t = 0;
  const passes = (v) => grounds.every((g) => ratio(v, g) >= min);
  while (!passes(c) && t < 1) {
    t += 0.04;
    c = mix(fg, pole, t);
  }
  return { c, adjusted: c !== fg };
}

class Refusal extends Error {}
const refuse = (message) => {
  throw new Refusal(message);
};

// --- source readers -------------------------------------------------------
export function parseRegistry(source) {
  const idsMatch = source.match(/PALETTE_IDS\s*=\s*(\[[\s\S]*?\])/);
  if (!idsMatch) refuse('refusing to build: could not read PALETTE_IDS from the registry');
  const ids = JSON.parse(idsMatch[1]);

  const start = source.indexOf('export const PALETTES');
  if (start < 0) refuse('refusing to build: could not read PALETTES from the registry');
  let body = source.slice(start).replace(/export const PALETTES\s*:[^=]*=/, 'return ');
  body = body.trim().replace(/;$/, '');
  let palettes;
  try {
    palettes = new Function(body)();
  } catch (error) {
    refuse(`refusing to build: the registry PALETTES block did not parse (${error.message})`);
  }
  return { ids, palettes };
}

const cssBlock = (css, theme) => {
  const m = css.match(new RegExp(`:root\\[data-theme="${theme}"\\]\\s*\\{([^}]*)\\}`));
  if (!m) refuse(`refusing to build: tokens.css has no :root[data-theme="${theme}"] block`);
  const vars = new Map();
  for (const line of m[1].split('\n')) {
    const v = line.match(/^\s*(--[a-z0-9-]+)\s*:\s*([^;]+);/i);
    if (v) vars.set(v[1], v[2].trim());
  }
  return vars;
};

const blendRgba = (value, ground) => {
  const m = value.match(/^rgba?\(\s*([\d.]+)[,\s]+([\d.]+)[,\s]+([\d.]+)(?:[,\s/]+([\d.]+))?\s*\)$/i);
  if (!m) return value;
  const [, r, g, b, a = '1'] = m;
  const top =
    '#' + [r, g, b].map((v) => Number(v).toString(16).padStart(2, '0')).join('');
  return mix(ground, top, Number(a));
};

export function parseTokens(css) {
  const read = (theme) => {
    const vars = cssBlock(css, theme);
    // The base palette states "no accent" by pinning --accent to var(--ink)
    // (direction 2026-11-23 §2c), so a token value may be a var() reference to
    // another token in the same theme block. Resolve those before any colour
    // maths; a literal hex passes through unchanged.
    const resolveVars = (value, depth = 0) => {
      const ref = value.match(/^var\(\s*(--[a-z0-9-]+)\s*(?:,[\s\S]*)?\)$/i);
      if (!ref) return value;
      if (depth > 8) refuse(`refusing to build: tokens.css ${theme} has a var() cycle at ${value}`);
      const next = vars.get(ref[1]);
      if (!next) {
        refuse(`refusing to build: tokens.css ${theme} references ${ref[1]} with no value`);
      }
      return resolveVars(next, depth + 1);
    };
    const need = (name) => {
      const v = vars.get(name);
      if (!v) refuse(`refusing to build: tokens.css ${theme} is missing ${name}`);
      return resolveVars(v);
    };
    const bg = need('--bg');
    const t = {
      bg,
      surface: need('--surface'),
      surface2: need('--surface-2'),
      hair: blendRgba(need('--hair'), bg),
      ink: need('--ink'),
      inkSoft: need('--ink-soft'),
      inkMute: need('--ink-mute'),
      accent: need('--accent'),
      danger: need('--danger'),
    };
    const family = {
      ok: need('--status-add'),
      warn: need('--status-trim'),
      info: need('--status-open'),
    };
    return { palette: t, family };
  };
  return { dark: read('dark'), light: read('light') };
}

// --- the table ------------------------------------------------------------
export function buildTable({ registrySource, tokensSource }) {
  const { ids, palettes } = parseRegistry(registrySource);

  if (ids.length !== RECORDED_REGISTRY_PALETTES) {
    refuse(
      `refusing to build: palette count changed — the registry lists ${ids.length} ` +
        `palettes, recorded count is ${RECORDED_REGISTRY_PALETTES}. ` +
        'Re-derive design-spec Appendix A for the new count, then update ' +
        'RECORDED_REGISTRY_PALETTES in this build.',
    );
  }
  const present = Object.keys(palettes);
  if (present.length !== ids.length) {
    refuse(
      `refusing to build: palette count mismatch — ${ids.length} ids in PALETTE_IDS, ` +
        `${present.length} palettes in PALETTES.`,
    );
  }
  const missing = ids.filter((id) => !palettes[id]);
  if (missing.length) {
    refuse(`refusing to build: registry has no palette body for ${missing.join(', ')}`);
  }

  const kit = parseTokens(tokensSource);
  const sources = { default: { dark: kit.dark.palette, light: kit.light.palette }, ...palettes };
  const families = { dark: kit.dark.family, light: kit.light.family };
  const order = ['default', ...ids];
  const themes = [];
  const report = [];

  for (const palette of order) {
    for (const mode of ['dark', 'light']) {
      const t = sources[palette][mode];
      if (!t) refuse(`refusing to build: ${palette} has no ${mode} mode`);

      // catppuccin-frappe and catppuccin-macchiato repeat their dark values in
      // light, so the light variant is not a distinct mode.
      if (
        palette !== 'default' &&
        mode === 'light' &&
        t.bg === sources[palette].dark.bg &&
        t.ink === sources[palette].dark.ink &&
        t.accent === sources[palette].dark.accent
      ) {
        continue;
      }

      const isDark = lum(t.bg) < 0.18; // the ground decides, not the mode label
      const pole = isDark ? '#FFFFFF' : '#000000';
      const grounds = [t.bg, t.surface];
      const adjusted = [];

      const ink = ensure(t.ink, grounds, TEXT_FLOOR, pole);
      if (ink.adjusted) adjusted.push('ink');
      const soft = ensure(t.inkSoft, grounds, TEXT_FLOOR, pole);
      if (soft.adjusted) adjusted.push('inkSoft');
      const mute = ensure(t.inkMute, grounds, TEXT_FLOOR, pole);
      if (mute.adjusted) adjusted.push('inkMute');
      const accent = ensure(t.accent, grounds, FILL_FLOOR, pole);
      if (accent.adjusted) adjusted.push('accent');
      const accentText = ensure(t.accent, grounds, TEXT_FLOOR, pole);
      if (accentText.adjusted) adjusted.push('accentText');

      const onAccent =
        ratio('#FFFFFF', accent.c) >= ratio('#000000', accent.c) ? '#FFFFFF' : '#000000';

      const family = families[isDark ? 'dark' : 'light'];
      const statusGrounds = [t.bg, t.surface, t.surface2];
      const status = {};
      for (const key of ['ok', 'warn', 'info']) {
        const r = ensure(family[key], statusGrounds, TEXT_FLOOR, pole);
        status[key] = r.c;
        if (r.adjusted) adjusted.push(key);
      }
      const danger = ensure(t.danger, statusGrounds, TEXT_FLOOR, pole);
      if (danger.adjusted) adjusted.push('danger');
      status.danger = danger.c;

      // control border: 45 percent from bg toward ink, floored at 3.1:1
      const edge = ensure(mix(t.bg, t.ink, 0.45), grounds, FILL_FLOOR, pole);

      const row = {
        id: `${palette}-${mode}`,
        palette,
        mode,
        bg: t.bg,
        surface: t.surface,
        surface2: t.surface2,
        hair: t.hair,
        edge: edge.c,
        ink: ink.c,
        soft: soft.c,
        mute: mute.c,
        accent: accent.c,
        accentText: accentText.c,
        onAccent,
        ok: status.ok,
        warn: status.warn,
        info: status.info,
        danger: status.danger,
        adjusted,
      };
      themes.push(row);

      const preStatus = Math.min(
        ...['ok', 'warn', 'info'].map((k) => minRatio(family[k], statusGrounds)),
        minRatio(t.danger, statusGrounds),
      );
      report.push({
        id: row.id,
        pre: {
          ink: minRatio(t.ink, grounds),
          soft: minRatio(t.inkSoft, grounds),
          mute: minRatio(t.inkMute, grounds),
          accentText: minRatio(t.accent, grounds),
          accent: minRatio(t.accent, grounds),
          status: preStatus,
          edge: minRatio(mix(t.bg, t.ink, 0.45), grounds),
        },
        post: {
          ink: minRatio(row.ink, grounds),
          soft: minRatio(row.soft, grounds),
          mute: minRatio(row.mute, grounds),
          accentText: minRatio(row.accentText, grounds),
          accent: minRatio(row.accent, grounds),
          status: Math.min(...['ok', 'warn', 'info', 'danger'].map((k) => minRatio(row[k], statusGrounds))),
          edge: minRatio(row.edge, grounds),
        },
        adjusted,
      });
    }
  }

  // Self-guard: never emit a table that misses its own floor.
  const below = [];
  for (const m of themes) {
    const grounds = [m.bg, m.surface];
    for (const key of ['ink', 'soft', 'mute', 'accentText']) {
      if (minRatio(m[key], grounds) < TEXT_FLOOR) below.push(`${m.id} ${key}`);
    }
    for (const key of ['ok', 'warn', 'info', 'danger']) {
      if (minRatio(m[key], [m.bg, m.surface, m.surface2]) < TEXT_FLOOR) {
        below.push(`${m.id} ${key}`);
      }
    }
    if (minRatio(m.accent, grounds) < FILL_FLOOR) below.push(`${m.id} accent`);
    if (minRatio(m.edge, grounds) < FILL_FLOOR) below.push(`${m.id} edge`);
  }
  if (below.length) {
    refuse(`refusing to build: ${below.length} pairs still miss the floor: ${below.join(', ')}`);
  }

  return {
    paletteCount: order.length,
    modeCount: themes.length,
    themes,
    report,
  };
}

export function renderReport(report) {
  const rows = report.map((r) => {
    const pair = (key) => `${n2(r.pre[key])}/${n2(r.post[key])}`;
    return (
      `${r.id.padEnd(26)}pre/post  ink ${pair('ink')}  soft ${pair('soft')}  ` +
      `mute ${pair('mute')}  accentText ${pair('accentText')}  accent ${pair('accent')}  ` +
      `status ${pair('status')}  edge ${pair('edge')}  ` +
      `nudged: ${r.adjusted.length ? r.adjusted.join(', ') : 'none'}`
    );
  });
  return [
    'theme                      pre/post ratios are the weakest ground (bg or surface);',
    '                           status is the weakest of bg, surface and surface-2.',
    ...rows,
    '',
  ].join('\n');
}

// --- evidence page --------------------------------------------------------
const SWATCHES = [
  ['bg', '--bg', 'ground'],
  ['surface', '--surface', 'ground'],
  ['surface-2', '--surface-2', 'ground'],
  ['hair', '--hair', 'ground'],
  ['edge', '--edge', 'line'],
  ['ink', '--ink', 'text'],
  ['soft', '--soft', 'text'],
  ['mute', '--mute', 'text'],
  ['accent', '--accent', 'fill'],
  ['accent-text', '--accent-text', 'text'],
  ['on-accent', '--on-accent', 'onfill'],
  ['ok', '--ok', 'status'],
  ['warn', '--warn', 'status'],
  ['info', '--info', 'status'],
  ['danger', '--danger', 'status'],
];
const KEY = {
  bg: 'bg', surface: 'surface', 'surface-2': 'surface2', hair: 'hair', edge: 'edge',
  ink: 'ink', soft: 'soft', mute: 'mute', accent: 'accent',
  'accent-text': 'accentText', 'on-accent': 'onAccent',
  ok: 'ok', warn: 'warn', info: 'info', danger: 'danger',
};

const swatchRatio = (mode, token, role) => {
  const value = mode[KEY[token]];
  if (role === 'text' || role === 'line' || role === 'fill') {
    const r = minRatio(value, [mode.bg, mode.surface]);
    return role === 'fill' ? `${n1(r)} fill` : `${n1(r)}`;
  }
  if (role === 'status') return `${n1(minRatio(value, [mode.bg, mode.surface, mode.surface2]))}`;
  if (role === 'onfill') return `${n1(ratio(value, mode.accent))}`;
  return '';
};

export function renderHtml(table) {
  const rows = table.themes
    .map((mode) => {
      const vars = SWATCHES.map(([token, prop]) => `${prop}:${mode[KEY[token]]}`).join(';');
      const swatches = SWATCHES.map(([token, , role]) => {
        const value = mode[KEY[token]];
        const note = swatchRatio(mode, token, role);
        return (
          `<li class="sw" data-token="${token}" data-role="${role}">` +
          `<i style="--chip:${value}"></i>` +
          `<span class="tok">${token}</span>` +
          `<code>${value}</code>` +
          (note ? `<span class="num">${note}</span>` : '') +
          '</li>'
        );
      }).join('');
      return (
        `<section class="mode" id="mode-${mode.id}" data-palette="${mode.palette}" ` +
        `data-mode="${mode.mode}" style="${vars}">` +
        `<div class="label"><b>${mode.id}</b>` +
        `<span class="nudge">${mode.adjusted.length ? 'nudged: ' + mode.adjusted.join(', ') : 'nudged: none'}</span></div>` +
        `<ul class="swatches">${swatches}</ul></section>`
      );
    })
    .join('\n');

  return `<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>digidev dashboard · L0 palette table</title>
<style>
  :root { color-scheme: dark; --page-bg:#000000; --page-ink:#ECEEF0; --page-soft:#9AA0A6; --page-hair:#1f1f1f; }
  * { box-sizing: border-box; }
  body { margin:0; background:var(--page-bg); color:var(--page-ink);
    font: 400 13px/18px ui-monospace, "SF Mono", Menlo, Consolas, monospace; }
  header { padding:24px 16px 16px; border-bottom:1px solid var(--page-hair); }
  h1 { margin:4px 0 8px; font-size:20px; line-height:28px; font-weight:700; }
  .kicker { margin:0; color:var(--page-soft); font-size:12px; line-height:16px; }
  .meta { margin:0 0 4px; color:var(--page-soft); font-size:12px; line-height:16px; max-width:70ch; }
  code { font: inherit; color:inherit; }
  main { padding:8px 0 24px; }
  .mode { display:grid; grid-template-columns: 200px minmax(0, 1fr); gap:16px;
    padding:10px 16px; background:var(--bg); color:var(--ink);
    border-bottom:1px solid var(--hair); }
  .mode[hidden] { display:none; }
  .label { display:flex; flex-direction:column; gap:2px; min-width:0; }
  .label b { font-size:13px; line-height:18px; font-weight:700; overflow-wrap:anywhere; }
  .nudge { color:var(--soft); font-size:12px; line-height:16px; overflow-wrap:anywhere; }
  .swatches { display:flex; flex-wrap:wrap; gap:4px; margin:0; padding:0; list-style:none; }
  .sw { display:grid; grid-template-columns: 24px auto; grid-template-rows: auto auto;
    align-items:center; gap:0 8px; padding:4px 8px 4px 4px; min-width:96px;
    border:1px solid var(--hair); }
  .sw i { grid-row:1 / span 2; width:24px; height:32px; background:var(--chip);
    border:1px solid var(--hair); }
  .sw .tok { font-size:12px; line-height:16px; color:var(--mute); }
  .sw code { font-size:12px; line-height:16px; }
  .sw .num { font-size:12px; line-height:16px; color:var(--soft); }
  .sw[data-role="ground"] .num { display:none; }
  footer { padding:16px; color:var(--page-soft); font-size:12px; line-height:16px;
    border-top:1px solid var(--page-hair); }
  @media (max-width: 760px) {
    .mode { grid-template-columns: minmax(0, 1fr); gap:8px; padding:8px 12px; }
    .sw { min-width:0; flex:1 1 132px; }
  }
</style>
</head>
<body>
<header>
  <p class="kicker">digidev dashboard · leaf L0 · tokens and palette table</p>
  <h1>The 64-mode palette table</h1>
  <p class="meta" id="summary">${table.paletteCount} palettes · ${table.modeCount} modes · text floor 4.6:1 · fills and control edges 3.1:1</p>
  <p class="meta">Each row is drawn on its own ground. Generated by <code>theme/palettes.build.mjs</code> from
    <code>palette-registry.ts</code> and <code>packages/design/tokens.css</code>; no source palette is edited.
    Ratios are WCAG 2 against the weaker of bg and surface (status: also surface-2).</p>
</header>
<main>
${rows}
</main>
<footer>Values after the contrast floor; <code>nudged</code> lists the tokens the floor moved. Source values stay in the source files.</footer>
<script>
  (function () {
    var only = (new URLSearchParams(location.search).get('mode') || '').split(',').filter(Boolean);
    if (!only.length) return;
    var shown = 0;
    document.querySelectorAll('section.mode').forEach(function (s) {
      var keep = only.indexOf(s.id.slice(5)) !== -1;
      s.hidden = !keep;
      if (keep) shown++;
    });
    document.getElementById('summary').textContent =
      shown + ' of ${table.modeCount} modes · text floor 4.6:1 · fills and control edges 3.1:1';
  })();
</script>
</body>
</html>
`;
}

// --- cli ------------------------------------------------------------------
const argOf = (name, fallback) => {
  const i = process.argv.indexOf(name);
  return i > -1 && process.argv[i + 1] ? process.argv[i + 1] : fallback;
};

function main() {
  const sources = resolveSources();
  const registryPath = argOf('--registry', sources.registry ?? sources.registryPath);
  const tokensPath = argOf('--tokens', sources.tokens ?? sources.tokensPath);
  const outPath = argOf('--out', DEFAULT_OUT);
  const htmlPath = argOf('--html', DEFAULT_HTML);

  const missing = [];
  if (!registryPath || !fs.existsSync(registryPath)) {
    missing.push(`registry: ${registryPath || 'no path resolved'}`);
  }
  if (!tokensPath || !fs.existsSync(tokensPath)) {
    missing.push(`tokens: ${tokensPath || 'no path resolved'}`);
  }
  if (missing.length) {
    refuse(
      `refusing to build: palette sources missing (${missing.join('; ')}). ` +
        'Set DIGIDEV_PALETTE_REGISTRY / DIGIDEV_DESIGN_TOKENS, or pass --registry / --tokens',
    );
  }

  const registrySource = fs.readFileSync(registryPath, 'utf8');
  const tokensSource = fs.readFileSync(tokensPath, 'utf8');
  const table = buildTable({ registrySource, tokensSource });

  fs.mkdirSync(path.dirname(outPath), { recursive: true });
  fs.mkdirSync(path.dirname(htmlPath), { recursive: true });
  fs.writeFileSync(outPath, JSON.stringify(table, null, 2) + '\n');
  fs.writeFileSync(htmlPath, renderHtml(table));

  const adjusted = table.report.filter((r) => r.adjusted.length).length;
  process.stdout.write(
    `palettes ${table.paletteCount}  modes ${table.modeCount}  ` +
      `tokens nudged in ${adjusted} modes\n`,
  );
  process.stdout.write(renderReport(table.report));
  process.stdout.write(`wrote ${outPath}\nwrote ${htmlPath}\n`);
}

// Run only when invoked directly: importing this module (the contrast tests
// import resolveSources) must not trigger a build.
const invokedDirectly =
  process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url);
if (invokedDirectly) {
  try {
    main();
  } catch (error) {
    if (error instanceof Refusal) {
      process.stderr.write(error.message + '\nNothing was written.\n');
      process.exit(1);
    }
    throw error;
  }
}
