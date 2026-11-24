// L? reports view tests — run from the clone/worktree root with vitest:
//   node_modules/.bin/vitest run digidev/dashboard/ui/reports.test.ts
//
// Contract (AUT-04a):
//   - a single self-contained page: no requests, no storage, no framework
//   - it is a SNAPSHOT of the end-of-day report, not a second renderer and
//     not a shell-out: no eod_report.py, no subprocess/child_process
//   - the committed content is an obviously fictional sample, and its whole
//     identity surface is allowlisted (INVENTED_SAMPLE_TEXT) rather than
//     denied by a list of remembered real names
//   - the real report is a local, gitignored copy opened directly; the page
//     never loads it (file:// has no request-free way to do that)
//   - the inline :root carries the 15 L0 tokens from theme/tokens.css
import { describe, it, expect } from 'vitest';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { STYLE, SCRIPT } from './reports';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const DASH = path.dirname(HERE);
const REPO = path.resolve(DASH, '../..');
const PAGE = path.join(HERE, 'reports.html');
const TOKENS_CSS = path.join(DASH, 'theme', 'tokens.css');
const GITIGNORE = path.join(REPO, '.gitignore');
const LOCAL_COPY = 'digidev/dashboard/ui/reports.local.html';

const read = (p: string): string => (fs.existsSync(p) ? fs.readFileSync(p, 'utf8') : '');

// Every committed fixture page, not just this one: a fake sample is only fake
// if none of them names a real person or a real client repo.
const fixtures = (dir: string = DASH): string[] => {
  const out: string[] = [];
  for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
    const p = path.join(dir, entry.name);
    if (entry.isDirectory()) out.push(...fixtures(p));
    else if (entry.name.endsWith('.html')) out.push(p);
  }
  return out;
};

// Short, literal denylist. digidev itself is the product this fixture belongs
// to and stays allowed; every other repo, client and person does not.
const REAL_IDENTIFIERS = [
  'Chris',
  'Stefan',
  'Apollo',
  'Gaia',
  'Zeus',
  'DataTap',
  '12X',
  'digithings',
  'digichat',
  'digigraph',
  'digiquant',
  'digisearch',
  'digivault',
  'digitrace',
  'digikey',
  'digibot',
  'digibase',
  'digiweb',
];

const SECTION_HEADINGS = [
  'Shipped today',
  'RC1 burn-down',
  'Tracks',
  'Risks + blockers',
  'Lanes',
  'Decisions waiting on the operator',
  'Cost snapshot',
  'Dashboard snapshot',
];

describe('reports.html — end-of-day snapshot page', () => {
  it('issues no request of any kind: no fetch, XHR, import(), storage or remote URL', () => {
    const html = read(PAGE);
    expect(html, 'reports.html missing').not.toBe('');
    expect(html).toMatch(/^<!doctype html>/i);
    // Prose may describe what the page must not do; executable content may not.
    const code = html.replace(/<!--[\s\S]*?-->/g, '');
    // A relative fetch() is still a request from a file:// page, so the APIs
    // are banned outright rather than only absolute URLs.
    for (const banned of [
      /\bfetch\b/,
      /\bXMLHttpRequest\b/,
      /\bimport\s*\(/,
      /localStorage|sessionStorage|indexedDB/,
    ]) {
      expect(code, `reports.html uses ${banned}`).not.toMatch(banned);
    }
    expect(code).not.toMatch(/https?:\/\//);
    // Protocol-relative references are requests too and are not matched above.
    expect(code).not.toMatch(/\b(?:src|href)\s*=\s*["']?\s*\/\//i);
    expect(code).not.toMatch(/url\(\s*["']?\/\//i);
    expect(code).not.toMatch(/<link[^>]+href|<img|src\s*=\s*["']http|@import|url\(\s*["']?http/i);
    expect(code).not.toMatch(/<script[^>]+\bsrc=/i);
  });

  it('never touches storage (the report source had localStorage; this page must not)', () => {
    const html = read(PAGE);
    expect(html, 'reports.html missing').not.toBe('');
    expect(html).not.toMatch(/localStorage|sessionStorage|indexedDB/);
  });

  it('is a snapshot: it mirrors the report sections and embeds no renderer or shell-out', () => {
    const html = read(PAGE);
    expect(html, 'reports.html missing').not.toBe('');
    for (const heading of SECTION_HEADINGS) {
      expect(html, `section "${heading}" missing`).toContain(`>${heading}</h2>`);
    }
    expect(html).toMatch(/End of day · \d{4}-\d{2}-\d{2}/);
    // Prose may say what this page is not; executable content may not call a renderer.
    const code = html.replace(/<!--[\s\S]*?-->/g, '');
    expect(code).not.toMatch(/eod_report|def render|subprocess|child_process|python3?\b/i);
    expect(code).not.toMatch(/\.py\b/);
  });

  it('ships an obviously fictional sample, labelled as such', () => {
    const html = read(PAGE);
    expect(html, 'reports.html missing').not.toBe('');
    expect(html).toMatch(/data-sample="fictional"/);
    expect(html.toLowerCase()).toContain('sample');
    expect(html.toLowerCase()).toContain('fictional');
    // Fictional fixture identity: no real repo, PR number or person.
    expect(html).toContain('example-org/example-repo');
    expect(html).toContain('Example Person');
    // No PR-style reference such as "#1234 A real title"; hex colours are fine.
    expect(html).not.toMatch(/#\d+\s+[A-Z][a-z]/);
  });

  it('links back to the shell, which links here (D3: both real pages are reachable)', () => {
    const html = read(PAGE);
    const shell = read(path.join(HERE, 'shell.html'));
    expect(html, 'reports.html missing').not.toBe('');
    expect(shell, 'shell.html missing').not.toBe('');
    // A usable return path: the reports page is not reachable only by typing a URL.
    expect(html).toMatch(/<a\b[^>]*\bdata-nav\b[^>]*\bhref="shell\.html"/);
    expect(shell).toMatch(/<a\b[^>]*\bdata-nav\b[^>]*\bhref="reports\.html"/);
  });

  it('documents the real-copy path as local and gitignored', () => {
    const html = read(PAGE);
    expect(html, 'reports.html missing').not.toBe('');
    expect(html).toContain(LOCAL_COPY.split('/').pop()!);
    expect(html.toLowerCase()).toContain('gitignored');
    expect(html).toContain('private/reports/eod/latest.html');
  });

  it('inlines exactly the 15 L0 tokens from tokens.css', () => {
    const html = read(PAGE);
    const tokens = read(TOKENS_CSS);
    expect(html, 'reports.html missing').not.toBe('');
    expect(tokens, 'tokens.css missing').not.toBe('');
    const pairs = (src: string) => {
      const out: Record<string, string> = {};
      for (const m of src.matchAll(/--([\w-]+):\s*(#[0-9a-fA-F]{6})/g)) {
        out[m[1]] = m[2].toLowerCase();
      }
      return out;
    };
    const rootBlock = html.match(/:root\s*{[^}]*}/)?.[0] ?? '';
    expect(pairs(rootBlock)).toEqual(pairs(tokens));
    expect(Object.keys(pairs(rootBlock))).toHaveLength(15);
  });

  it('inline style and script are exactly the canonical blocks in reports.ts', () => {
    const html = read(PAGE);
    expect(html, 'reports.html missing').not.toBe('');
    const grab = (tag: string, id: string): string => {
      const m = html.match(new RegExp(`<${tag} id="${id}">([\\s\\S]*?)</${tag}>`));
      expect(m, `${tag}#${id} missing`).toBeTruthy();
      return m![1].trim();
    };
    expect(grab('style', 'reports-style')).toBe(STYLE);
    expect(grab('script', 'reports-script')).toBe(SCRIPT);
  });

  it('the local real copy is gitignored so private priorities cannot be committed', () => {
    const ignore = read(GITIGNORE);
    expect(ignore, '.gitignore missing').not.toBe('');
    const lines = ignore.split(/\r?\n/).map((l) => l.trim());
    expect(lines).toContain(LOCAL_COPY);
  });
});

describe('committed dashboard fixtures are entirely fictional', () => {
  it('no fixture page under dashboard/**/*.html names a real person, client or repo', () => {
    const files = fixtures();
    // A zero here would mean the walker is broken, not that the tree is clean.
    expect(files.length).toBeGreaterThan(1);
    const hits: string[] = [];
    for (const file of files) {
      const src = read(file);
      for (const id of REAL_IDENTIFIERS) {
        const escaped = id.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
        if (new RegExp(`\\b${escaped}\\b`, 'i').test(src)) {
          hits.push(`${path.relative(DASH, file)}: ${id}`);
        }
      }
      for (const mail of src.match(/[\w.+-]+@[\w-]+(?:\.[\w-]+)+/g) ?? []) {
        hits.push(`${path.relative(DASH, file)}: ${mail}`);
      }
    }
    expect(hits, `real identifiers in committed fixtures: ${hits.join('; ')}`).toEqual([]);
  });
});

// --- Sample-content allowlist -----------------------------------------------
//
// The denylist above catches the identifiers somebody remembered to list,
// which cannot show that a sample is invented: an unlisted real name would
// ship. So the fixture is declared the other way round. INVENTED_SAMPLE_TEXT
// is the complete identity surface each sample page may render — every name,
// org, repo ref and thread title — and STRUCTURAL_WORDS is the small set of
// non-identity words the page itself is allowed to say. Every capitalised
// token in the sample region must resolve to one of the two, so an undeclared
// real person, client or repo fails whether or not it is on a denylist.
//
// The sample region is <main> minus the page's own chrome (nav, header,
// footer, headings), with comments stripped so prose about the rule is not
// read as sample content. Attribute values are included: a name in an
// aria-label or data-* value is still sample text.
//
// What this catches: any capitalised word, and any lower-case repo-shaped ref
// ("acme-internal"), that is not declared. What it cannot catch is a real
// single lower-case word that reads like ordinary prose ("digichat") — no
// allowlist can tell that from "workspace" without a full dictionary, so the
// denylist above keeps scanning every file byte-for-byte as the second net.
const INVENTED_SAMPLE_TEXT: Record<string, string[]> = {
  // The reports view's example end-of-day report.
  'ui/reports.html': [
    'example-org/example-repo', // org/repo tag on both shipped items
    'example-repo Idle', // lane ledger line
    'second-repo Idle', // second lane ledger line
    'Example Person', // risk owner
    'Example milestone', // burn-down milestone
    'Example track', // track name
    'Second track', // second track name
  ],
  // The card example — the fixture that carried the old real names.
  'ui/card.html': [
    'Trials e2e: local steps 1 to 3',
    'Module docs pass',
    'Example capture readiness',
    'PR review: catalogue typecheck',
    'Approve studio and voice plans',
    'Dashboard redesign, design only',
    'Dot sample', // the five status-dot cards
    'example#9',
    'example-org#188',
    'example-org#73',
    'example-org#116',
    'second-repo#101',
  ],
};

// The extractor's permitted non-identity words. Deliberately a literal list and
// not a "first word of a text node" wildcard: a wildcard would let a real name
// through at the start of any sentence, which is the hole this test closes.
// Each entry says why it is not an identity, and the count is capped below so
// the list cannot drift into a denylist with extra steps.
const STRUCTURAL_WORDS: Array<[string, string]> = [
  // The sample notice's own label ("SAMPLE — FICTIONAL CONTENT.").
  ['SAMPLE', 'notice label'],
  ['FICTIONAL', 'notice label'],
  ['CONTENT', 'notice label'],
  // Article, conjunction or pronoun that opens ordinary filler prose.
  ['A', 'opens "A fictional line about placeholder work"'],
  ['Another', 'opens "Another invented status line"'],
  ['Every', 'opens the notice sentence'],
  ['The', 'opens the notice second sentence'],
  // The fixture's own label on each filler block ("Sample decision: ...").
  ['Sample', 'fixture label on filler lines'],
  // Status and generic words the page defines.
  ['Idle', 'lane status word'],
  ['PR', 'generic label, never a number or title'],
  // Card field labels the page itself defines.
  ['Worker', 'card field label'],
  ['Next', 'card field label'],
  ['Owner', 'card field label'],
  ['State', 'card field label'],
  ['Updated', 'card field label'],
  // Filler body lines that open with a verb or a lettered id; no identity.
  ['Wait', 'opens "Wait for the image."'],
  ['Review', 'opens "Review the next five."'],
  ['Address', 'opens "Address review notes."'],
  ['Show', 'opens "Show the mocks to the operator."'],
  ['Leaf', 'opens "Leaf B: device tests."'],
  ['B', 'the lettered leaf id in that line'],
  ['Stored', 'opens "Stored card — no live thread read."'],
  // Section labels carried in aria-label, which the extractor reads too.
  ['Six', 'opens "Six chrome states"'],
  ['Status', 'opens "Status dot shapes"'],
  // Real tool names shown in a card body: tooling, not a person or a client.
  ['glm-5', 'worker model name (glm-5.3)'],
  ['claude-code', 'worker tool name'],
];

// A name written as &#65;pollo still renders as a name, so entities are decoded
// before tokenising; otherwise encoding would be a way around the allowlist.
const NAMED_ENTITIES: Record<string, string> = {
  amp: '&',
  lt: '<',
  gt: '>',
  quot: '"',
  apos: "'",
  nbsp: ' ',
  mdash: '—',
  ndash: '–',
  middot: '·',
};
const decodeEntities = (s: string): string => {
  const cp = (n: number, m: string): string =>
    Number.isFinite(n) && n > 0 && n <= 0x10ffff ? String.fromCodePoint(n) : m;
  return s
    .replace(/&#x([0-9a-f]+);/gi, (m, hex: string) => cp(parseInt(hex, 16), m))
    .replace(/&#(\d+);/g, (m, dec: string) => cp(Number(dec), m))
    .replace(/&([a-z]+);/gi, (m, name: string) => NAMED_ENTITIES[name.toLowerCase()] ?? m);
};

// Text nodes and attribute values of a page's sample region. Kept apart
// because the repo-shaped scan applies to visible text only: markup class
// names ("chip-slot") are the page's own furniture, not sample content.
const sampleRegion = (file: string): { text: string[]; attrs: string[] } => {
  const html = read(path.join(DASH, file));
  expect(html, `${file} missing`).not.toBe('');
  const main = html.match(/<main\b[^>]*>([\s\S]*?)<\/main>/i)?.[1];
  expect(main, `${file} has no <main>`).toBeTruthy();
  const region = main!
    .replace(/<!--[\s\S]*?-->/g, ' ')
    .replace(/<(nav|header|footer)\b[\s\S]*?<\/\1>/gi, ' ')
    .replace(/<h[1-6]\b[\s\S]*?<\/h[1-6]>/gi, ' ');
  const text = region
    .replace(/<[^>]+>/g, '\n')
    .split('\n')
    .map((s) => s.replace(/\s+/g, ' ').trim())
    .filter(Boolean);
  const attrs = [...region.matchAll(/\b[a-z-]+="([^"]*)"/g)].map((m) => m[1]);
  return { text: text.map(decodeEntities), attrs: attrs.map(decodeEntities) };
};

const wordTokens = (s: string): string[] => s.match(/[A-Za-z][A-Za-z0-9]*(?:['’-][A-Za-z0-9]+)*/g) ?? [];
const capitalised = (s: string): string[] => wordTokens(s).filter((t) => /^[A-Z]/.test(t));
// Repo-shaped: two or more lower-case parts joined by hyphens ("acme-internal").
// A real client repo is often lower case, so capitals alone would miss it.
const repoShaped = (s: string): string[] => wordTokens(s).filter((t) => /^[a-z]+(?:-[a-z0-9]+)+$/.test(t));

describe('the fictional samples are allowlisted, not deny-listed', () => {
  it('every identity-shaped token in a sample is declared, so an unlisted name fails', () => {
    const structural = new Set(STRUCTURAL_WORDS.map(([word]) => word));
    const failures: string[] = [];
    for (const [file, entities] of Object.entries(INVENTED_SAMPLE_TEXT)) {
      const region = sampleRegion(file);
      const strings = [...region.text, ...region.attrs];
      // A near-empty extraction would make this test pass by finding nothing.
      expect(strings.length, `${file}: extractor found no sample text`).toBeGreaterThan(10);
      // Every token of a declared entity counts as declared, lower case too.
      const declared = new Set(structural);
      for (const entity of entities) for (const token of wordTokens(entity)) declared.add(token);
      for (const s of strings) {
        for (const token of capitalised(s)) {
          if (!declared.has(token)) failures.push(`${file}: "${token}" in "${s}"`);
        }
      }
      for (const s of region.text) {
        for (const token of repoShaped(s)) {
          if (!declared.has(token)) failures.push(`${file}: repo-shaped "${token}" in "${s}"`);
        }
      }
    }
    expect(failures, `undeclared identity tokens in sample content:\n${failures.join('\n')}`).toEqual([]);
  });

  it('every declared invented entity appears in its sample, so the list cannot rot', () => {
    const missing: string[] = [];
    for (const [file, entities] of Object.entries(INVENTED_SAMPLE_TEXT)) {
      expect(entities.length, `${file}: no invented entities declared`).toBeGreaterThan(5);
      const region = sampleRegion(file);
      // Joined, so a lane label and its status still read as one line.
      const joined = [...region.text, ...region.attrs].join(' ').replace(/\s+/g, ' ').toLowerCase();
      for (const entity of entities) {
        if (!joined.includes(entity.toLowerCase())) missing.push(`${file}: "${entity}"`);
      }
    }
    expect(missing, `declared invented entities absent from the sample:\n${missing.join('\n')}`).toEqual([]);
  });

  it('keeps the structural exception list small and every entry justified', () => {
    const words = STRUCTURAL_WORDS.map(([word]) => word);
    expect(new Set(words).size, 'duplicate structural word').toBe(words.length);
    for (const [word, why] of STRUCTURAL_WORDS) {
      expect(why.trim().length, `"${word}" needs a reason`).toBeGreaterThan(3);
    }
    // A list that keeps growing is the denylist again with extra steps.
    expect(words.length).toBeLessThanOrEqual(30);
  });

  it('decodes entity-encoded text before tokenising, so encoding is not a bypass', () => {
    expect(decodeEntities('&#65;pollo and &#x41;thena &amp; &#99999999;'))
      .toBe('Apollo and Athena & &#99999999;');
  });
});
