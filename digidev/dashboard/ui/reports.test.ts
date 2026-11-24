// L? reports view tests — run from the clone/worktree root with vitest:
//   node_modules/.bin/vitest run digidev/dashboard/ui/reports.test.ts
//
// Contract (AUT-04a):
//   - a single self-contained page: no requests, no storage, no framework
//   - it is a SNAPSHOT of the end-of-day report, not a second renderer and
//     not a shell-out: no eod_report.py, no subprocess/child_process
//   - the committed content is an obviously fictional sample, and every string
//     it renders is declared exactly (INVENTED_SAMPLE_TEXT); the real-name
//     denylist is only a backstop, never the proof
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
// Two nets, in this order of strength.
//
// REAL_IDENTIFIERS above is the weak one and stays only as a backstop: it catches
// names somebody remembered to list, byte-for-byte in every fixture. It cannot
// show a sample is invented.
//
// The strong one is the other way round: every string a sample region renders is
// declared verbatim, per file, so an undeclared string fails whether it is a
// person, a company, a lower-case product word or a capitalised word nobody
// listed. Matching is at element level — each text node's exact trimmed text
// (whitespace runs collapsed, nothing else changed) and the five attributes that
// put a string in front of a reader (alt, title, aria-label, value,
// placeholder). An iframe's srcdoc is markup rather than a string, so its value
// is parsed and that SAME extraction runs over it, frame inside frame, until a
// depth cap that fails the test instead of stopping. There is no token
// splitting, no capitalisation rule and no structural exception list.
//
// The hole this replaces is exactly why there is no token allowlist. Two shapes
// passed the old guard on head 9096f9cb9d: `<p>Next plc</p>` inside the sample
// region (because "Next" was a structural word, so a real listed company passed)
// and a lower-case real-looking word such as "sequoia" inside a sentence
// (because capitalisation was the only trigger). An escape hatch for "harmless"
// words is the vulnerability, so the guard no longer distinguishes structural
// from content: a label that legitimately repeats ("Worker", "Sheet 1 of 2") is
// declared with a reason, and that is the whole surface.
//
// The region is explicit markup, not a heuristic:
//   - reports.html marks it on <main data-sample="fictional">;
//   - card.html carries no marker and its whole <main> is the fixture. It is
//     pinned by canonical STYLE/SCRIPT tests, so the region is named here
//     rather than added to the page.
const SAMPLE_ROOT: Record<string, RegExp> = {
  'ui/reports.html': /<main\b[^>]*\bdata-sample="fictional"[^>]*>/i,
  'ui/card.html': /<main\b[^>]*>/i,
};

// A declaring entry: the exact rendered string, and why it is not an identity.
// The reason is the price of admission — boilerplate that repeats is declared
// like any other string, not exempted.
type DeclaredSampleString = { text: string; reason: string };

// The reports view's example end-of-day report. Chrome (nav, header, footer) is
// inside the marked region and is declared too: carving it out would reintroduce
// the structural judgement that was the hole.
const REPORTS_SAMPLE: DeclaredSampleString[] = [
  { text: 'Pages', reason: 'nav aria-label the page itself defines' },
  { text: 'Shell', reason: 'nav link text to the sibling shell page' },
  { text: 'digidev dashboard · reports', reason: 'page kicker, not sample content' },
  { text: 'End of day · 2031-04-01', reason: 'sample report heading and date' },
  { text: 'Snapshot of private/reports/eod/latest.html · sample only, no live read.', reason: 'header meta line about the local copy' },
  { text: 'SAMPLE — FICTIONAL CONTENT.', reason: 'the sample notice label' },
  { text: "Every name, repo, number and figure below is invented to show the view's shape. The real report holds private priorities and is never committed.", reason: 'the sample notice sentence' },
  { text: 'Shipped today', reason: 'section heading the page defines' },
  { text: 'example-org/example-repo', reason: 'the fixture org/repo tag on both shipped items' },
  { text: 'PR alpha Example change landed in the fixture', reason: 'shipped-item prose with a fixture PR label' },
  { text: 'PR beta Another fictional merge', reason: 'second shipped-item prose line' },
  { text: 'RC1 burn-down', reason: 'section heading the page defines' },
  { text: 'Example milestone · due 2031-05-01 ·', reason: 'burn-down meta line before the day count' },
  { text: '30', reason: 'days-left figure in the burn-down line' },
  { text: 'days left', reason: 'unit word after the day count' },
  { text: 'Example milestone 42 percent closed', reason: 'meter aria-label stating the same figure' },
  { text: '21 closed · 29 open · 50 total · 42%', reason: 'burn-down figures line' },
  { text: 'Tracks', reason: 'section heading the page defines' },
  { text: 'Example track', reason: 'track name label' },
  { text: 'A fictional line about placeholder work', reason: 'track description filler' },
  { text: 'Second track', reason: 'second track name label' },
  { text: 'Another invented status line', reason: 'second track description filler' },
  { text: 'Risks + blockers', reason: 'section heading the page defines' },
  { text: 'Example Person', reason: 'risk owner label, deliberately not a person' },
  { text: 'Sample blocker: the fixture is waiting on nothing', reason: 'blocker prose line' },
  { text: 'Lanes', reason: 'section heading the page defines' },
  { text: 'example-repo', reason: 'lane repo label' },
  { text: 'Idle · sample ledger line', reason: 'lane status line, repeated on both lanes' },
  { text: 'second-repo', reason: 'second lane repo label' },
  { text: 'Decisions waiting on the operator', reason: 'section heading the page defines' },
  { text: 'Sample decision: approve the fictional plan.', reason: 'decision line' },
  { text: 'Cost snapshot', reason: 'section heading the page defines' },
  { text: 'Sample cost: zero — this is a fixture, not a spend report.', reason: 'cost figure line, zero for the fixture' },
  { text: 'Dashboard snapshot', reason: 'section heading the page defines' },
  { text: 'Sample: 4 awaiting you · 2 running · 1 in review.', reason: 'dashboard figure line' },
  { text: 'Snapshot captured 2031-04-01 18:00 UTC. Real copy: write', reason: 'footer sentence before the first code path' },
  { text: 'private/reports/eod/latest.html', reason: 'footer code path to the private report' },
  { text: ', copy it to', reason: 'footer connector before the second code path' },
  { text: 'digidev/dashboard/ui/reports.local.html', reason: 'footer code path to the gitignored copy' },
  { text: '(gitignored) and open that file directly. This page never loads it.', reason: 'footer closing sentence' },
];

// The card fixture: six chrome states and five status-dot cards, each rendering
// five field labels and five values. That structure is why this list is longer
// than the reports one — 40 would mean dropping rendered fields from the guard.
const CARD_SAMPLE: DeclaredSampleString[] = [
  { text: 'digidev dashboard · leaf L3', reason: 'page kicker, not sample content' },
  { text: 'Card and status dot', reason: 'page heading' },
  { text: 'Fixture page for the six chrome states and the five status shapes. Title is the heading; the id is never the heading. No network, no storage.', reason: 'page meta sentence' },
  { text: 'Six chrome states', reason: 'section aria-label' },
  { text: 'Chrome states', reason: 'section heading the page defines' },
  { text: 'running', reason: 'status word the page defines' },
  { text: 'Trials e2e: local steps 1 to 3', reason: 'card title placeholder' },
  { text: 'example#9 · 3h', reason: 'card subtitle: fixture ref and age' },
  { text: 'Worker', reason: 'card field label' },
  { text: 'glm-5.3', reason: 'worker model value' },
  { text: 'Next', reason: 'card field label (the word that was a structural exception)' },
  { text: 'Wait for the image.', reason: 'next-action value' },
  { text: 'Owner', reason: 'card field label' },
  { text: 't3 · glm-5.3', reason: 'owner value: worker id and model' },
  { text: 'State', reason: 'card field label' },
  { text: 'Updated', reason: 'card field label' },
  { text: '3h ago', reason: 'updated-age value' },
  { text: 'idle', reason: 'status word the page defines' },
  { text: 'Module docs pass', reason: 'card title placeholder' },
  { text: 'example-org#188 · 4h', reason: 'card subtitle: fixture ref and age' },
  { text: 'Review the next five.', reason: 'next-action value' },
  { text: 't3', reason: 'owner value: worker id' },
  { text: '4h ago', reason: 'updated-age value' },
  { text: 'Example capture readiness', reason: 'card title placeholder' },
  { text: 'example-org#73 · 30m', reason: 'card subtitle: fixture ref and age' },
  { text: 'Leaf B: device tests.', reason: 'next-action value' },
  { text: '30m ago', reason: 'updated-age value' },
  { text: 'in review', reason: 'status word the page defines' },
  { text: 'PR review: catalogue typecheck', reason: 'card title placeholder' },
  { text: 'open PR', reason: 'chip label the page defines' },
  { text: 'example-org#116 · 2h', reason: 'card subtitle: fixture ref and age' },
  { text: 'Address review notes.', reason: 'next-action value' },
  { text: 'you', reason: 'owner value for the operator' },
  { text: '2h ago', reason: 'updated-age value' },
  { text: 'awaiting you', reason: 'status word and chip label, repeated' },
  { text: 'Approve studio and voice plans', reason: 'card title placeholder' },
  { text: 'second-repo#101 · 1d 12h', reason: 'card subtitle: fixture ref and age' },
  { text: 'Approve, change or defer.', reason: 'next-action value' },
  { text: '1d 12h ago', reason: 'updated-age value' },
  { text: 'Dashboard redesign, design only', reason: 'card title placeholder' },
  { text: 'workspace · 20m', reason: 'stored-card subtitle' },
  { text: 'Stored card — no live thread read.', reason: 'stored-card note the page defines' },
  { text: 'claude-code', reason: 'worker tool value' },
  { text: 'Show the mocks to the operator.', reason: 'next-action value' },
  { text: 'idle · stored card, no live thread read', reason: 'state value on the stored card' },
  { text: '20m ago', reason: 'updated-age value' },
  { text: 'Status dot shapes', reason: 'section aria-label' },
  { text: 'Status dots', reason: 'section heading the page defines' },
  { text: 'Dot sample: running', reason: 'status-dot card title' },
  { text: 'sample · 1m', reason: 'status-dot card subtitle' },
  { text: 'n/a', reason: 'next-action placeholder on dot cards' },
  { text: '1m ago', reason: 'updated-age value' },
  { text: 'Dot sample: idle', reason: 'status-dot card title' },
  { text: 'Dot sample: awaiting', reason: 'status-dot card title' },
  { text: 'Dot sample: review', reason: 'status-dot card title' },
  { text: 'failed', reason: 'status word the page defines' },
  { text: 'Dot sample: failed', reason: 'status-dot card title' },
];

const INVENTED_SAMPLE_TEXT: Record<string, DeclaredSampleString[]> = {
  'ui/reports.html': REPORTS_SAMPLE,
  'ui/card.html': CARD_SAMPLE,
};

// The declared list is the whole surface, so it is bounded per file. reports.html
// sits on the cap; card.html's six-card fixture renders 57 distinct strings and
// is capped just above them.
const MAX_DECLARED: Record<string, number> = {
  'ui/reports.html': 40,
  'ui/card.html': 60,
};

// A reason that only restates the string is decoration, not a justification.
const VACUOUS_REASON = /^(n\/?a|todo|tbd|reason|because|sample|text|content|boilerplate|needed|ok)\.?$/i;

// Attributes that show a string to a reader or assistive tech. data-* is not
// included: an id in data-id is not rendered sample content.
const SAMPLE_ATTRS = ['alt', 'title', 'aria-label', 'value', 'placeholder'];

// `srcdoc` is the one attribute whose value is not a string but a whole document
// the browser renders. It is therefore not extracted as a string: the value is
// parsed and the SAME extraction runs over it, so a declared-string failure, a
// missing declaration and the denylist all apply to it with no second list.
const SRCDOC_ATTR =
  /(?:^|\s)srcdoc\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s"'=<>`]+))/i;

// A frame inside a frame is still one rendered page, so recursion is bounded
// rather than unbounded. Hitting the cap FAILS the test (see extract below):
// stopping quietly at the cap would be an escape hatch for anything nested
// deeper, which is the whole class of hole this guard exists to close. Plain
// markup nests only twice (a double-quoted srcdoc can hold a single-quoted one,
// and no further), and deeper nesting written with entities such as &quot;
// extracts as one opaque string that is still undeclared and still fails, so the
// cap is defence in depth: it is proven by lowering it in a mutation, not by a
// fixture.
const MAX_SRCDOC_DEPTH = 4;

type SampleString = { value: string; line: number };
type Token = { text: string; index: number };

// Tokens of an HTML fragment: text runs and tags. The tag scan is quote-aware so
// a '>' inside a quoted attribute value does not end the tag — srcdoc's value is
// markup, so a naive <[^>]*> scan would cut the tag at the first inner '>' and
// read the rest of the value as if it were page text. Comments and entities are
// left exactly as written: an escaped spelling is a different string, not a safe
// one (the entity test below depends on that).
const tokens = (src: string): Token[] => {
  const out: Token[] = [];
  let i = 0;
  while (i < src.length) {
    if (src[i] !== '<') {
      const next = src.indexOf('<', i);
      const end = next === -1 ? src.length : next;
      out.push({ text: src.slice(i, end), index: i });
      i = end;
      continue;
    }
    let j = i + 1;
    let quote = '';
    let afterEq = false;
    while (j < src.length) {
      const c = src[j];
      if (quote) {
        if (c === quote) quote = '';
      } else if (c === '>') {
        j += 1;
        break;
      } else if (c === '=') {
        afterEq = true;
      } else if (c === '"' || c === "'") {
        // A quote only opens a value directly after '=', so an apostrophe in
        // unquoted text cannot swallow the rest of the document.
        if (afterEq) quote = c;
        afterEq = false;
      } else if (!/\s/.test(c)) {
        afterEq = false;
      }
      j += 1;
    }
    out.push({ text: src.slice(i, j), index: i });
    i = j;
  }
  return out;
};

// Every string the sample region of `file` renders, in document order, with the
// page line it comes from so a failure names file:line. `source` is the page text
// (default: read from disk) so a test can run the guard over a mutated copy
// without touching the committed page.
const sampleStrings = (file: string, source?: string): SampleString[] => {
  const html = source ?? read(path.join(DASH, file));
  expect(html, `${file} missing`).not.toBe('');
  const root = SAMPLE_ROOT[file];
  expect(root, `${file}: no sample region declared`).toBeTruthy();
  const open = root.exec(html);
  expect(open, `${file}: sample region not found`).toBeTruthy();
  const tag = /^<([a-z0-9-]+)/i.exec(open![0])![1];
  const start = open!.index + open![0].length;
  // The matching close tag by depth, so a nested container cannot cut the region
  // short and hide what follows it.
  const tags = new RegExp(`<\\/?${tag}\\b[^>]*>`, 'gi');
  tags.lastIndex = start;
  let depth = 1;
  let close = -1;
  for (let t = tags.exec(html); t; t = tags.exec(html)) {
    if (t[0].startsWith('</')) depth -= 1;
    else if (!t[0].endsWith('/>')) depth += 1;
    if (depth === 0) {
      close = t.index;
      break;
    }
  }
  expect(close, `${file}: sample region is not closed`).toBeGreaterThan(start);
  // Comments are not rendered, so they are blanked in place: offsets, and
  // therefore line numbers, survive. An LI marker would be a way to say a real
  // name in prose without it being read as sample content.
  const region = html
    .slice(start, close)
    .replace(/<!--[\s\S]*?-->/g, (c) => c.replace(/[^\n]/g, ' '));
  // Absolute page offsets, so a string inside a nested frame still reports the
  // line of the page a reader would open.
  const lineAt = (abs: number): number => html.slice(0, abs).split('\n').length;
  const out: SampleString[] = [];
  const record = (raw: string, abs: number): void => {
    // Exact trimmed text: whitespace runs become one space, every other
    // character is compared as rendered. A name is not made safe by wrapping the
    // line, and an entity spelling is simply a different, undeclared string.
    const value = raw.replace(/\s+/g, ' ').trim();
    if (value) out.push({ value, line: lineAt(abs) });
  };
  const attrRe = new RegExp(
    `\\b(${SAMPLE_ATTRS.join('|')})\\s*=\\s*(?:"([^"]*)"|'([^']*)'|([^\\s"'=<>` + '`' + `]+))`,
    'gi',
  );
  // One extraction, applied at every level. `depth` counts frames, not elements:
  // the page is 0, its srcdoc is 1, that frame's srcdoc is 2. Past the cap the
  // guard fails instead of returning a partial list, because a silent stop is an
  // escape hatch for exactly the content that renders to a reader.
  const extract = (src: string, base: number, depth: number): void => {
    for (const tok of tokens(src)) {
      if (!tok.text.startsWith('<')) {
        record(tok.text, base + tok.index);
        continue;
      }
      for (const a of tok.text.matchAll(attrRe)) {
        record(a[2] ?? a[3] ?? a[4] ?? '', base + tok.index + a.index!);
      }
      const sd = SRCDOC_ATTR.exec(tok.text);
      if (!sd) continue;
      const inner = sd[1] ?? sd[2] ?? sd[3] ?? '';
      if (!inner.trim()) continue;
      expect(
        depth + 1,
        `${file}:${lineAt(base + tok.index + sd.index)}: srcdoc nested deeper than ` +
          `${MAX_SRCDOC_DEPTH} frames — raise MAX_SRCDOC_DEPTH deliberately, do not skip the frame`,
      ).toBeLessThanOrEqual(MAX_SRCDOC_DEPTH);
      extract(inner, base + tok.index + sd.index!, depth + 1);
    }
  };
  extract(region, start, 0);
  return out;
};

const declaredIn = (file: string): Set<string> =>
  new Set((INVENTED_SAMPLE_TEXT[file] ?? []).map((d) => d.text));

// Strings this page renders but has not declared. This is the guard, and it is
// what the injection tests below drive.
const undeclaredStrings = (file: string, source?: string): SampleString[] => {
  const declared = declaredIn(file);
  return sampleStrings(file, source).filter((s) => !declared.has(s.value));
};

const describeUndeclared = (failures: SampleString[]): string =>
  failures.map((f) => `"${f.value}"`).join('; ');

describe('the fictional samples are declared exactly, not token-allowlisted', () => {
  it('declares the exact text of every string in the sample region, so any unlisted one fails', () => {
    const failures: string[] = [];
    for (const file of Object.keys(INVENTED_SAMPLE_TEXT)) {
      const strings = sampleStrings(file);
      // A near-empty extraction would make this pass by finding nothing.
      expect(strings.length, `${file}: extractor found no sample strings`).toBeGreaterThan(15);
      const seen = new Set<string>();
      for (const s of strings) {
        if (seen.has(s.value)) continue;
        seen.add(s.value);
        if (!declaredIn(file).has(s.value)) failures.push(`${file}:${s.line}: "${s.value}"`);
      }
    }
    expect(
      failures,
      `undeclared strings in sample content (declare each verbatim with a reason):\n${failures.join('\n')}`,
    ).toEqual([]);
  });

  it('every declared string still renders, so the list cannot rot', () => {
    const missing: string[] = [];
    for (const [file, entries] of Object.entries(INVENTED_SAMPLE_TEXT)) {
      expect(entries.length, `${file}: nothing declared`).toBeGreaterThan(10);
      const rendered = new Set(sampleStrings(file).map((s) => s.value));
      for (const entry of entries) {
        if (!rendered.has(entry.text)) missing.push(`${file}: "${entry.text}"`);
      }
    }
    expect(missing, `declared strings absent from the page:\n${missing.join('\n')}`).toEqual([]);
  });

  it('caps each declared list and every entry says why it is not an identity', () => {
    for (const [file, entries] of Object.entries(INVENTED_SAMPLE_TEXT)) {
      const texts = entries.map((e) => e.text);
      expect(new Set(texts).size, `${file}: duplicate declared string`).toBe(texts.length);
      expect(texts.length, `${file}: no cap declared for this file`).toBeLessThanOrEqual(
        MAX_DECLARED[file],
      );
      // A list that keeps growing is a denylist with extra steps; the cap is the
      // bound that stops the whole surface drifting.
      expect(texts.length, `${file}: declared list is suspiciously short`).toBeGreaterThan(20);
      for (const entry of entries) {
        expect(entry.reason.trim().length, `${file}: "${entry.text}" needs a real reason`).toBeGreaterThan(11);
        expect(entry.reason.trim(), `${file}: "${entry.text}" reason is vacuous`).not.toMatch(VACUOUS_REASON);
      }
    }
  });

  // Every injection here adds one element inside the marked region of the real
  // page, so the guard is driven by the same mutation a reader would see.
  const inject = (markup: string): string => {
    const html = read(PAGE);
    const injected = html.replace('</main>', `  ${markup}\n</main>`);
    expect(injected, 'injection point missing').not.toBe(html);
    return injected;
  };

  // No committed fixture page carries an iframe today, so without this fixture
  // the srcdoc branch would be present but never executed — and a path no test
  // runs is not a guard. Both strings are already declared, so this proves the
  // frame's content is EXTRACTED (a rejection alone would not).
  it('extracts text and named attributes from an iframe srcdoc, not just the frame tag', () => {
    const injected = inject(
      `<iframe srcdoc="<p>Shipped today</p><img alt='Example track'>"></iframe>`,
    );
    const strings = sampleStrings('ui/reports.html', injected).map((s) => s.value);
    expect(strings, 'srcdoc text node not extracted').toContain('Shipped today');
    expect(strings, 'srcdoc attribute not extracted').toContain('Example track');
    expect(describeUndeclared(undeclaredStrings('ui/reports.html', injected))).toBe('');
  });

  // srcdoc is rendered as a page: the name is in no outer text node and in no
  // attribute a reader sees, so nothing but extracting the frame finds it. Both
  // spellings are here because only the escaped one passed the old guard.
  it('rejects a real company name placed in an iframe srcdoc', () => {
    for (const markup of [
      `<iframe srcdoc="Next plc"></iframe>`,
      `<iframe srcdoc="&lt;p&gt;Next plc&lt;/p&gt;"></iframe>`,
    ]) {
      const failures = undeclaredStrings('ui/reports.html', inject(markup));
      expect(describeUndeclared(failures), `a name in srcdoc must not pass: ${markup}`).toContain(
        'Next plc',
      );
    }
  });

  it('rejects an undeclared lower-case word inside srcdoc text', () => {
    const failures = undeclaredStrings(
      'ui/reports.html',
      inject(`<iframe srcdoc="<p>A fictional line about sequoia work</p>"></iframe>`),
    );
    expect(describeUndeclared(failures), 'a lower-case real word in srcdoc must not pass').toContain(
      'sequoia',
    );
  });

  it('reaches a name in a frame nested two srcdoc levels deep', () => {
    const injected = inject(
      `<iframe srcdoc="<iframe srcdoc='<p>Next plc</p>'></iframe>"></iframe>`,
    );
    const failures = undeclaredStrings('ui/reports.html', injected);
    expect(describeUndeclared(failures), 'a nested frame must not hide a name').toContain(
      'Next plc',
    );
  });

  // Two shapes that passed the token allowlist on head 9096f9cb9d, where a
  // structural-word escape hatch let `Next` through and only capitalised words
  // were candidates at all. The injected page is the real page with one element
  // added, so this is the same mutation the reviewer ran, not a synthetic string.
  it('rejects a real company name injected into the sample region', () => {
    const html = read(PAGE);
    const injected = html.replace('</main>', '  <p>Next plc</p>\n</main>');
    expect(injected, 'injection point missing').not.toBe(html);
    const failures = undeclaredStrings('ui/reports.html', injected);
    expect(describeUndeclared(failures), 'a real listed company must not pass').toContain('Next plc');
  });

  it('rejects an undeclared lower-case word inside a sentence', () => {
    const html = read(PAGE);
    const injected = html.replace(
      'A fictional line about placeholder work',
      'A fictional line about sequoia work',
    );
    expect(injected, 'injection point missing').not.toBe(html);
    const failures = undeclaredStrings('ui/reports.html', injected);
    expect(describeUndeclared(failures), 'a lower-case real word must not pass').toContain('sequoia');
  });

  it('rejects a name hidden behind an HTML entity, because that spelling is not declared', () => {
    const html = read(PAGE);
    const injected = html.replace('</main>', '  <p>&#65;da Lovelace</p>\n</main>');
    expect(injected, 'injection point missing').not.toBe(html);
    const failures = undeclaredStrings('ui/reports.html', injected);
    expect(failures.length, 'an entity-encoded name must not pass').toBeGreaterThan(0);
  });
});
