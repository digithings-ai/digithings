// L0: the 64-mode palette table and its contrast floor.
// Run with plain node:  node digidev/dashboard/theme/contrast.test.mjs
//
// The build is exercised through its command line, so these tests check what
// ships (the generated table, the page, tokens.css) rather than internals;
// only the pure source-path resolver is imported. Ratios here are computed by
// this file, independently of the build.
//
// Sources resolve via DIGIDEV_PALETTE_REGISTRY / DIGIDEV_DESIGN_TOKENS or
// repo-root-relative paths (see palettes.build.mjs). When a source is absent
// the source-dependent tests skip with a named reason — CI without the
// sibling digiquant-web checkout stays green.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { resolveSources } from './palettes.build.mjs';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const DASH = path.dirname(HERE);
const BUILD = path.join(HERE, 'palettes.build.mjs');
const GENERATED = path.join(HERE, 'themes.generated.json');
const TOKENS = path.join(HERE, 'tokens.css');
const PAGE = path.join(DASH, 'docs', 'l0-palette.html');
const SCRATCH = path.join(DASH, '.agent-tmp');

// Same resolution rule as the build: environment first, then repo-root-
// relative paths; no machine-specific default. Null means the source is
// absent, and the source-dependent tests below skip with a named reason.
const SOURCES = resolveSources();
const REGISTRY = SOURCES.registry;
const MISSING_SOURCES = [
  SOURCES.registry ? null : 'palette registry',
  SOURCES.tokens ? null : 'design tokens',
].filter(Boolean);
const SKIP =
  MISSING_SOURCES.length > 0
    ? `palette sources absent: ${MISSING_SOURCES.join(', ')} (set DIGIDEV_PALETTE_REGISTRY / DIGIDEV_DESIGN_TOKENS)`
    : false;

// Set when this file is spawned by its own portability guard below, so the
// guard does not recurse into itself.
const IS_CHILD = process.env.DIGIDEV_CONTRAST_TEST_CHILD === '1';

// design-spec 8.1, in the order Appendix A lists them.
const PALETTES = [
  'default', 'aura', 'ayu', 'catppuccin', 'catppuccin-frappe',
  'catppuccin-macchiato', 'cobalt2', 'cursor', 'dracula', 'everforest',
  'flexoki', 'github', 'gruvbox', 'kanagawa', 'material', 'matrix', 'mercury',
  'monokai', 'nightowl', 'nord', 'one-dark', 'osaka-jade', 'orng',
  'lucent-orng', 'palenight', 'rosepine', 'solarized', 'synthwave84',
  'tokyonight', 'vesper', 'vercel', 'zenburn', 'carbonfox',
];
// These two have identical dark and light values in the registry, so the
// light variant is not a distinct mode.
const DARK_ONLY = new Set(['catppuccin-frappe', 'catppuccin-macchiato']);

const EXPECTED_IDS = PALETTES.flatMap((p) =>
  DARK_ONLY.has(p) ? [`${p}-dark`] : [`${p}-dark`, `${p}-light`],
);

const TOKEN_KEYS = [
  'bg', 'surface', 'surface2', 'hair', 'edge', 'ink', 'soft', 'mute',
  'accent', 'accentText', 'onAccent', 'ok', 'warn', 'info', 'danger',
];
const CSS_PROPS = {
  bg: '--bg', surface: '--surface', surface2: '--surface-2', hair: '--hair',
  edge: '--edge', ink: '--ink', soft: '--soft', mute: '--mute',
  accent: '--accent', accentText: '--accent-text', onAccent: '--on-accent',
  ok: '--ok', warn: '--warn', info: '--info', danger: '--danger',
};

// --- independent WCAG 2 contrast maths ------------------------------------
const rgb = (hex) => {
  const n = parseInt(hex.slice(1), 16);
  return [(n >> 16) & 255, (n >> 8) & 255, n & 255];
};
const toHex = (a) =>
  '#' +
  a
    .map((v) => Math.round(Math.max(0, Math.min(255, v))).toString(16).padStart(2, '0'))
    .join('');
const mix = (a, b, t) => {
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
const ratio = (a, b) => {
  const l1 = lum(a);
  const l2 = lum(b);
  return (Math.max(l1, l2) + 0.05) / (Math.min(l1, l2) + 0.05);
};
const r2 = (n) => Math.round(n * 100) / 100;

// --- helpers --------------------------------------------------------------
function run(args = []) {
  return spawnSync(process.execPath, [BUILD, ...args], {
    encoding: 'utf8',
    cwd: DASH,
  });
}

function buildOrFail(args = []) {
  assert.ok(
    fs.existsSync(BUILD),
    `missing ${BUILD}: the build (commit 2 of this leaf) has not landed yet`,
  );
  const r = run(args);
  assert.equal(
    r.status,
    0,
    `build exited ${r.status}\nstdout:\n${r.stdout}\nstderr:\n${r.stderr}`,
  );
  return r;
}

const table = () => JSON.parse(fs.readFileSync(GENERATED, 'utf8'));
const byId = () => new Map(table().themes.map((m) => [m.id, m]));
const expectRow = (id, values) => {
  const row = byId().get(id);
  assert.ok(row, `mode ${id} is missing from the generated table`);
  for (const key of TOKEN_KEYS) {
    assert.equal(
      row[key].toLowerCase(),
      values[key].toLowerCase(),
      `${id} ${key}: Appendix A says ${values[key]}, build emitted ${row[key]}`,
    );
  }
};

// One build for the read-only tests below.
let built = null;
const ensureBuilt = () => {
  if (!built) built = buildOrFail();
  return built;
};

// --- 0. portability guards --------------------------------------------------
// Registered in the parent process only; the child spawned by the second
// guard carries DIGIDEV_CONTRAST_TEST_CHILD and skips them to avoid recursion.
if (!IS_CHILD) {
  test('theme builders carry no private machine paths', () => {
    // Markers are assembled so this file itself stays clean of the literals.
    const markers = ['/' + 'Users' + '/', 'chris' + 'stefan'];
    for (const file of [BUILD, path.join(HERE, 'contrast.test.mjs')]) {
      const text = fs.readFileSync(file, 'utf8');
      for (const marker of markers) {
        assert.ok(
          !text.includes(marker),
          `${path.basename(file)} must not embed the private marker ${JSON.stringify(marker)}`,
        );
      }
    }
  });

  test('the suite skips cleanly when palette sources are absent', () => {
    const absentRegistry = path.join(SCRATCH, 'absent-registry.ts');
    const absentTokens = path.join(SCRATCH, 'absent-tokens.css');
    assert.ok(!fs.existsSync(absentRegistry) && !fs.existsSync(absentTokens));
    const r = spawnSync(process.execPath, [path.join(HERE, 'contrast.test.mjs')], {
      encoding: 'utf8',
      cwd: DASH,
      env: {
        ...process.env,
        DIGIDEV_PALETTE_REGISTRY: absentRegistry,
        DIGIDEV_DESIGN_TOKENS: absentTokens,
        DIGIDEV_CONTRAST_TEST_CHILD: '1',
      },
    });
    assert.equal(
      r.status,
      0,
      `suite must exit 0 when sources are absent\nstdout:\n${r.stdout}\nstderr:\n${r.stderr}`,
    );
    assert.match(r.stdout, /skipped [1-9]/, 'absent sources must skip tests, not run or fail them');
    assert.match(r.stdout, /palette sources absent/, 'the skip must name its reason');
  });
}

// --- 1. the table ---------------------------------------------------------
test('the build emits 64 modes across 33 palettes', { skip: SKIP }, () => {
  ensureBuilt();
  const data = table();
  assert.equal(data.themes.length, 64, 'mode count');
  assert.equal(data.paletteCount, 33, 'palette count');
  assert.deepEqual(
    data.themes.map((m) => m.id),
    EXPECTED_IDS,
    'mode ids and order must match design-spec 8.1',
  );
});

test('theme names match design-spec 8.1', { skip: SKIP }, () => {
  ensureBuilt();
  const data = table();
  const names = [...new Set(data.themes.map((m) => m.palette))];
  assert.deepEqual(names, PALETTES);
  for (const mode of ['dark', 'light']) {
    const ids = data.themes.filter((m) => m.mode === mode).map((m) => m.palette);
    for (const id of ids) assert.ok(PALETTES.includes(id), `unknown palette ${id}`);
  }
  for (const id of DARK_ONLY) {
    assert.ok(
      !data.themes.some((m) => m.id === `${id}-light`),
      `${id} is dark-only in the registry, so it must not emit a light mode`,
    );
  }
});

test('the build prints a pre/post contrast report for every mode', { skip: SKIP }, () => {
  const r = ensureBuilt();
  for (const id of EXPECTED_IDS) {
    const line = r.stdout.split('\n').find((l) => l.startsWith(id + ' '));
    assert.ok(line, `no report line for ${id}`);
    assert.match(line, /pre\/post/, `${id} report line must show pre/post ratios`);
  }
});

// --- 2. the floor ---------------------------------------------------------
test('every text pair reaches 4.6:1', { skip: SKIP }, () => {
  ensureBuilt();
  const failures = [];
  for (const m of table().themes) {
    const text = ['ink', 'soft', 'mute', 'accentText'];
    for (const key of text) {
      for (const ground of ['bg', 'surface']) {
        const got = ratio(m[key], m[ground]);
        if (got < 4.6) failures.push(`${m.id} ${key} on ${ground} = ${r2(got)}`);
      }
    }
    for (const key of ['ok', 'warn', 'info', 'danger']) {
      for (const ground of ['bg', 'surface', 'surface2']) {
        const got = ratio(m[key], m[ground]);
        if (got < 4.6) failures.push(`${m.id} ${key} on ${ground} = ${r2(got)}`);
      }
    }
  }
  assert.deepEqual(failures, [], `text below the 4.6 floor:\n${failures.join('\n')}`);
});

test('every fill and control edge reaches 3.1:1', { skip: SKIP }, () => {
  ensureBuilt();
  const failures = [];
  for (const m of table().themes) {
    for (const ground of ['bg', 'surface']) {
      const fill = ratio(m.accent, m[ground]);
      if (fill < 3.1) failures.push(`${m.id} accent fill on ${ground} = ${r2(fill)}`);
      const edge = ratio(m.edge, m[ground]);
      if (edge < 3.1) failures.push(`${m.id} edge on ${ground} = ${r2(edge)}`);
    }
    const onAccent = ratio(m.onAccent, m.accent);
    if (onAccent < 4.5) failures.push(`${m.id} onAccent on accent = ${r2(onAccent)}`);
  }
  assert.deepEqual(failures, [], `fills below the 3.1 floor:\n${failures.join('\n')}`);
});

test('default-dark needs no nudge, and the shipped rows match Appendix A', { skip: SKIP }, () => {
  ensureBuilt();
  const dark = byId().get('default-dark');
  assert.deepEqual(dark.adjusted, [], 'default-dark must ship untouched');

  // Pure grounds (direction 2026-11-23 §2): dark #000, light #fff, hairline
  // alphas composited to hex by the build. The base palette carries no accent
  // (§2c), so --accent and --accent-text resolve to ink.
  expectRow('default-dark', {
    bg: '#000000', surface: '#101214', surface2: '#16181C', hair: '#1f1f1f',
    edge: '#6a6b6c', ink: '#ECEEF0', soft: '#9AA0A6', mute: '#7D8389',
    accent: '#ECEEF0', accentText: '#ECEEF0', onAccent: '#000000',
    ok: '#1EC98A', warn: '#E0B341', info: '#5AD4F0', danger: '#E94959',
  });
  expectRow('default-light', {
    bg: '#FFFFFF', surface: '#F5F5F7', surface2: '#EDEDF0', hair: '#e6e6e6',
    edge: '#898b8c', ink: '#14181B', soft: '#5C636A', mute: '#666C73',
    accent: '#14181B', accentText: '#14181B', onAccent: '#FFFFFF',
    ok: '#177954', warn: '#895e1f', info: '#1a7488', danger: '#C32232',
  });
  expectRow('solarized-light', {
    bg: '#fdf6e3', surface: '#f1ecdb', surface2: '#ebe7d7', hair: '#caccc1',
    edge: '#818580', ink: '#546a70', soft: '#586c70', mute: '#5e6869',
    accent: '#268bd2', accentText: '#1d6aa0', onAccent: '#000000',
    ok: '#167451', warn: '#845a1d', info: '#196f83', danger: '#c32232',
  });
  expectRow('carbonfox-light', {
    bg: '#8e8e8e', surface: '#888888', surface2: '#838383', hair: '#707070',
    edge: '#3c3c3c', ink: '#161616', soft: '#1e1e1e', mute: '#1d1d1d',
    accent: '#003c67', accentText: '#002138', onAccent: '#FFFFFF',
    ok: '#051912', warn: '#221808', info: '#05181c', danger: '#34090e',
  });
});

// --- 3. determinism -------------------------------------------------------
test('the generated JSON and the page are byte-identical on a rerun', { skip: SKIP }, () => {
  ensureBuilt();
  const json = fs.readFileSync(GENERATED);
  const page = fs.readFileSync(PAGE);
  buildOrFail();
  assert.ok(json.equals(fs.readFileSync(GENERATED)), 'themes.generated.json drifted on rerun');
  assert.ok(page.equals(fs.readFileSync(PAGE)), 'l0-palette.html drifted on rerun');
});

// --- 4. the page and tokens.css ------------------------------------------
test('the palette page is static and shows all 64 modes', { skip: SKIP }, () => {
  ensureBuilt();
  const html = fs.readFileSync(PAGE, 'utf8');
  assert.ok(!/https?:\/\//i.test(html), 'the page must not contain a URL');
  assert.ok(!/\bfetch\s*\(|XMLHttpRequest|<link\b|<img\b|<script[^>]+src=/i.test(html),
    'the page must make no requests');
  for (const id of EXPECTED_IDS) {
    assert.ok(html.includes(`id="mode-${id}"`), `page is missing a row for ${id}`);
  }
});

test('tokens.css carries the 15 properties at default-dark values', { skip: SKIP }, () => {
  ensureBuilt();
  assert.ok(fs.existsSync(TOKENS), `missing ${TOKENS}`);
  const css = fs.readFileSync(TOKENS, 'utf8');
  const props = new Map(
    [...css.matchAll(/(--[a-z0-9-]+)\s*:\s*([^;]+);/gi)].map((m) => [m[1], m[2].trim()]),
  );
  const dark = byId().get('default-dark');
  assert.equal(props.size, 15, `expected 15 custom properties, found ${props.size}`);
  for (const key of TOKEN_KEYS) {
    const prop = CSS_PROPS[key];
    assert.equal(props.get(prop)?.toLowerCase(), dark[key].toLowerCase(), `${prop} value`);
  }
});

// --- 5. mutation: a 3:1 ink is nudged ------------------------------------
test('a mutated palette with ink at 3:1 is nudged until it passes', { skip: SKIP }, () => {
  assert.ok(fs.existsSync(REGISTRY), `missing palette source ${REGISTRY}`);
  fs.mkdirSync(SCRATCH, { recursive: true });
  const source = fs.readFileSync(REGISTRY, 'utf8');
  const bg = '#15141b'; // aura-dark
  const weakInk = mix(bg, '#ffffff', 0.33);
  const beforeBg = ratio(weakInk, bg);
  assert.ok(beforeBg > 2.6 && beforeBg < 3.4, `fixture ink should sit near 3:1, got ${r2(beforeBg)}`);

  const mutated = source.replace(
    /("aura":\s*\{\s*dark:\s*\{[\s\S]*?\bink:\s*")[^"]+(")/,
    (_all, head, tail) => head + weakInk + tail,
  );
  assert.notEqual(mutated, source, 'could not mutate the aura dark ink in the registry copy');
  const tmpRegistry = path.join(SCRATCH, 'registry-ink-3to1.ts');
  const tmpOut = path.join(SCRATCH, 'themes-ink-3to1.json');
  const tmpPage = path.join(SCRATCH, 'themes-ink-3to1.html');
  fs.writeFileSync(tmpRegistry, mutated);

  const r = buildOrFail([
    '--registry', tmpRegistry,
    '--out', tmpOut,
    '--html', tmpPage,
  ]);
  const row = JSON.parse(fs.readFileSync(tmpOut, 'utf8')).themes.find((m) => m.id === 'aura-dark');
  const weakest = (fg, mode) => Math.min(ratio(fg, mode.bg), ratio(fg, mode.surface));
  const after = weakest(row.ink, row);
  const before = weakest(weakInk, row);
  assert.ok(after >= 4.6, `nudged ink still reads ${r2(after)} on bg`);
  assert.notEqual(row.ink.toLowerCase(), weakInk.toLowerCase(), 'ink was not moved');
  assert.ok(row.adjusted.includes('ink'), `adjusted list must name ink, got ${row.adjusted}`);
  const line = r.stdout.split('\n').find((l) => l.startsWith('aura-dark '));
  assert.ok(line, 'no report line for aura-dark');
  const pair = line.match(/ink (\d+\.\d{2})\/(\d+\.\d{2})/);
  assert.ok(pair, `report must show the ink pre/post pair, got: ${line}`);
  assert.ok(
    Math.abs(Number(pair[1]) - before) < 0.01 && Math.abs(Number(pair[2]) - after) < 0.01,
    `report shows ${pair[1]}/${pair[2]}, expected ${r2(before)}/${r2(after)}`,
  );
});

// --- 6. mutation: a changed palette count is refused ----------------------
test('a changed palette count is refused with a clear message', { skip: SKIP }, () => {
  assert.ok(fs.existsSync(REGISTRY), `missing palette source ${REGISTRY}`);
  fs.mkdirSync(SCRATCH, { recursive: true });
  const source = fs.readFileSync(REGISTRY, 'utf8');
  // Drop the last id only: same file, one palette fewer than the recorded count.
  const mutated = source.replace(/,\s*"carbonfox"(\s*\])/, '$1');
  assert.notEqual(mutated, source, 'could not shorten PALETTE_IDS in the registry copy');
  const tmpRegistry = path.join(SCRATCH, 'registry-31-palettes.ts');
  fs.writeFileSync(tmpRegistry, mutated);

  const before = fs.existsSync(GENERATED) ? fs.readFileSync(GENERATED) : null;
  const r = run(['--registry', tmpRegistry]);
  assert.equal(r.status, 1, 'the build must exit nonzero on a changed palette count');
  assert.match(`${r.stdout}${r.stderr}`, /refus/i, 'refusal message must say it refused');
  assert.match(`${r.stdout}${r.stderr}`, /palette count/i);
  if (before) {
    assert.ok(
      before.equals(fs.readFileSync(GENERATED)),
      'a refused run must not touch the generated table',
    );
  }
});

test.after(() => {
  for (const name of [
    'registry-ink-3to1.ts', 'themes-ink-3to1.json', 'themes-ink-3to1.html',
    'registry-31-palettes.ts',
  ]) {
    fs.rmSync(path.join(SCRATCH, name), { force: true });
  }
});
