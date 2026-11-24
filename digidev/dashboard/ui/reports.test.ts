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
import { Window } from 'happy-dom';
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
// The strong one is the other way round: every string a sample page renders is
// declared verbatim, per file, so an undeclared string fails whether it is a
// person, a company, a lower-case product word or a capitalised word nobody
// listed. Matching is at element level, over a PARSED document: each text node's
// exact trimmed text (whitespace runs collapsed, nothing else changed; an entity
// is the character a reader sees, so `&#65;da` is the string "Ada"), plus the
// attributes that put a string in front of a reader or a screen reader.
//
// The attribute set is exactly: alt, title, aria-label, aria-description,
// aria-valuetext, aria-roledescription, aria-placeholder, value, placeholder,
// `content` on <meta> (the name means something else elsewhere), every `data-*`
// value, and srcdoc. data-* is in the set in full because CSS can render any
// attribute value with content: attr(), so "a data-* value that is rendered"
// cannot be decided by reading the markup — and a naming rule that tried to
// decide it would be the same escape hatch this guard exists to close.
// Text can also reach the page with no text node behind it: CSS `content:`
// strings are collected from every <style> element and every inline style
// attribute (see contentStrings below), a `content: attr(x)` reference is
// resolved by collecting x's value from every element that has one (see
// contentAttrRefs below), and <title> is collected as document.title because
// the head is inside the walk. srcdoc's value is markup rather than a string, so
// it is parsed and the SAME walk runs over it, frame inside frame, to a depth cap
// that fails the test instead of stopping. <script> subtrees are code and are not
// executed, so their text is never walked; instead the page's whole script list
// is compared against a declared one, so a script added later fails (see
// SCRIPT_SURFACE).
// Comments are not text nodes and never reach the walk. There is no token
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
// The region is a node in that parsed tree, never a slice of the markup: a slice
// has to guess where an element ends, and a `</main>` written inside a quoted
// attribute (an srcdoc value) ended it early, so everything after that point
// rendered unguarded. A tree knows where the element ends.
//   - reports.html marks the node on <main data-sample="fictional">;
//   - card.html carries no marker and its whole <main> is the fixture. It is
//     pinned by canonical STYLE/SCRIPT tests, so the region is named here
//     rather than added to the page.
// The selector names WHICH page is being asserted; it does not bound the
// extraction. The walk covers the whole document (head and body), because the
// title, the meta contents, the <html> data-* hooks and anything referenced
// from outside the region (aria-describedby, aria-labelledby) are still shown
// to a reader or announced by a screen reader. The selector must match exactly
// ONE node. One that could match two is a hole, so a second match fails the
// test instead of silently guarding the first.
const SAMPLE_ROOT: Record<string, string> = {
  'ui/reports.html': '[data-sample="fictional"]',
  'ui/card.html': 'main',
};

// A declaring entry: the exact rendered string, and why it is not an identity.
// The reason is the price of admission — boilerplate that repeats is declared
// like any other string, not exempted.
type DeclaredSampleString = { text: string; reason: string };

// The reports view's example end-of-day report. Chrome (nav, header, footer) is
// inside the marked region and is declared too: carving it out would reintroduce
// the structural judgement that was the hole.
const REPORTS_SAMPLE: DeclaredSampleString[] = [
  { text: 'fictional', reason: 'the region marker attribute on <main>, not sample content' },
  // The document around the sample region: the walk covers head and body, so
  // the tab title, the two <meta> contents and the <html> theme hook are shown
  // to a reader too and are declared like any other string.
  { text: 'digidev · reports', reason: 'document.title, shown in the tab' },
  { text: 'width=device-width,initial-scale=1', reason: 'meta viewport content in head' },
  { text: 'light dark', reason: 'meta color-scheme content in head' },
  { text: 'default-dark', reason: 'data-theme hook on <html>' },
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
  // The document around the fixture: the walk covers head and body, so the tab
  // title, the two <meta> contents and the <html> theme hook are declared too.
  { text: 'digidev · card', reason: 'document.title, shown in the tab' },
  { text: 'width=device-width,initial-scale=1', reason: 'meta viewport content in head' },
  { text: 'light dark', reason: 'meta color-scheme content in head' },
  { text: 'default-dark', reason: 'data-theme hook on <html>' },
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
  // The fixture's own data-* hook values. They are in the guard because CSS can
  // render any attribute value with content: attr(), so a data-* value is not
  // less visible than text; declaring them keeps the set honest rather than
  // carving out the ones that look structural.
  { text: 'awaiting', reason: 'data-chrome and data-dot hook value' },
  { text: '1', reason: 'data-await counter on the awaiting card' },
  { text: 'default', reason: 'data-chrome state value' },
  { text: 'hover', reason: 'data-chrome state value' },
  { text: 'focus', reason: 'data-chrome state value' },
  { text: 'open', reason: 'data-chrome state value' },
  { text: 'stored', reason: 'data-chrome state value' },
  { text: 'review', reason: 'data-dot state value (the label is "in review")' },
  { text: 'card-default', reason: 'data-id hook on the default card' },
  { text: 'card-hover', reason: 'data-id hook on the hover card' },
  { text: 'card-focus', reason: 'data-id hook on the focus card' },
  { text: 'card-open', reason: 'data-id hook on the open card' },
  { text: 'card-awaiting', reason: 'data-id hook on the awaiting card' },
  { text: 'card-stored', reason: 'data-id hook on the stored card' },
  { text: 'dot-running', reason: 'data-id hook on the running dot card' },
  { text: 'dot-idle', reason: 'data-id hook on the idle dot card' },
  { text: 'dot-awaiting', reason: 'data-id hook on the awaiting dot card' },
  { text: 'dot-review', reason: 'data-id hook on the review dot card' },
  { text: 'dot-failed', reason: 'data-id hook on the failed dot card' },
];

const INVENTED_SAMPLE_TEXT: Record<string, DeclaredSampleString[]> = {
  'ui/reports.html': REPORTS_SAMPLE,
  'ui/card.html': CARD_SAMPLE,
};

// The declared list is the whole surface, so it is bounded per file. reports.html
// has 45 rendered strings and sits on the cap; card.html's six-card fixture
// renders 80 distinct strings and is capped just above them.
const MAX_DECLARED: Record<string, number> = {
  'ui/reports.html': 45,
  'ui/card.html': 82,
};

// A reason that only restates the string is decoration, not a justification.
const VACUOUS_REASON = /^(n\/?a|todo|tbd|reason|because|sample|text|content|boilerplate|needed|ok)\.?$/i;

// Attributes that show a string to a reader or assistive tech. `data-*` joins
// this set in the walk (every value, no naming rule) and `content` only on
// <meta>; the block comment above says why the set is exactly this one.
// aria-valuetext, aria-roledescription and aria-placeholder are in the set
// because they are announced in place of, or in addition to, the element's text.
const RENDERED_ATTRS = [
  'alt',
  'title',
  'aria-label',
  'aria-description',
  'aria-valuetext',
  'aria-roledescription',
  'aria-placeholder',
  'value',
  'placeholder',
];

// `srcdoc` is the one attribute whose value is not a string but a whole document
// the browser renders. It is therefore not recorded as a string: the value is
// parsed and the SAME walk runs over it, so a declared-string failure, a missing
// declaration and the denylist all apply to it with no second list.
const SRCDOC_ATTR = 'srcdoc';

// A script is code and this guard never executes a page, so a script's text is
// never walked. What is checkable is that the page carries exactly the scripts
// it declares: an added script is how text gets rendered while staying outside
// the walk, which is the hole this list closes. The one script on reports.html
// is additionally pinned byte-for-byte by the canonical STYLE/SCRIPT test, so a
// same-id script whose text changed is owned there rather than here.
const SCRIPT_TAG = 'script';

type DeclaredScript = { id: string; text: string };

// card.html's script is not generated from a module, so its pinned text lives
// here. The pin is exact rather than a search for a name: every edit moves the
// text, including a name assembled from pieces, which a literal search would
// miss. Changing that script means pasting the new text here, the same trade the
// reports.html pin already makes.
const CARD_SCRIPT = `// Theme from ?theme= only (default-dark / default-light for screenshots). No storage.
(function(){
  var LIGHT={bg:'#FBFBF9',surface:'#FFFFFF','surface-2':'#F4F4F1',hair:'#e3e3e2',edge:'#8d8f8f',ink:'#14181B',soft:'#5C636A',mute:'#666C73',accent:'#0C7C71','accent-text':'#0C7C71','on-accent':'#FFFFFF',ok:'#177954',warn:'#8F6220',info:'#1a7488',danger:'#C32232'};
  var DARK={bg:'#0A0E0C',surface:'#121417','surface-2':'#171A1E',hair:'#202422',edge:'#707373',ink:'#ECEEF0',soft:'#9AA0A6',mute:'#7D8389',accent:'#3DD6C4','accent-text':'#3DD6C4','on-accent':'#000000',ok:'#1EC98A',warn:'#E0B341',info:'#5AD4F0',danger:'#E94959'};
  var q=new URLSearchParams(location.search).get('theme');
  var id=(q==='default-light'||q==='default-dark')?q
    :(matchMedia('(prefers-color-scheme: light)').matches?'default-light':'default-dark');
  var t=id==='default-light'?LIGHT:DARK;
  var s=document.documentElement.style;
  Object.keys(t).forEach(function(k){s.setProperty('--'+k,t[k]);});
  s.colorScheme=id.endsWith('light')?'light':'dark';
  document.documentElement.dataset.theme=id;
})();`;

const SCRIPT_SURFACE: Record<string, DeclaredScript[]> = {
  'ui/reports.html': [{ id: 'reports-script', text: SCRIPT }],
  'ui/card.html': [{ id: '', text: CARD_SCRIPT }],
};

// CSS `content:` puts text on the page with no text node behind it. The string
// payload ("…" / '…') is text and is compared directly; `none` and `normal`
// render nothing; `counter()` renders a number and is not comparable.
const contentStrings = (css: string): string[] => {
  const out: string[] = [];
  for (const decl of css.matchAll(/(?:^|[;{\s])content\s*:\s*([^;}]*)/gi)) {
    for (const str of decl[1].matchAll(/"((?:[^"\\]|\\.)*)"|'((?:[^'\\]|\\.)*)'/g)) {
      out.push(str[1] ?? str[2] ?? '');
    }
  }
  return out;
};

// `content: attr(id)` renders an attribute value, so the rendered text is in the
// document and not in the stylesheet — ignoring it leaves a name that reaches a
// reader without ever entering the walk. Resolving which element a selector
// targets is out of reach of a static check, so the fail-closed direction is
// taken instead: the referenced attribute's value is collected from every
// element that carries one. Over-collecting can only make the guard noisy, which
// is fixed by declaring the string; under-collecting is the hole this replaces.
const contentAttrRefs = (css: string): string[] => {
  const out: string[] = [];
  for (const decl of css.matchAll(/(?:^|[;{\s])content\s*:\s*([^;}]*)/gi)) {
    for (const ref of decl[1].matchAll(/\battr\(\s*([-\w]+)/gi)) out.push(ref[1]);
  }
  return out;
};

// A frame inside a frame is still one rendered page, so recursion is bounded
// rather than unbounded. Hitting the cap FAILS the test (see the walk below):
// stopping quietly at the cap would be an escape hatch for anything nested
// deeper, which is the whole class of hole this guard exists to close. The
// parser decodes an entity before it parses, so a srcdoc written with &quot;
// nests for real rather than extracting as one opaque string — the cap is what
// stops it, and it is proven by lowering it in a mutation, not by a fixture.
const MAX_SRCDOC_DEPTH = 4;

type SampleString = { value: string; line: number };

// The page is parsed, never sliced: a parser owns the boundary of an element, so
// a '>' or a `</main>` inside a quoted attribute cannot end anything early. The
// parser is happy-dom, already a devDependency of packages/ui and apps/digichat
// and therefore installed at the repo root; this suite adds no dependency.
const parsePage = (html: string): Document => {
  const window = new Window({ url: 'about:blank' });
  window.document.write(html);
  return window.document as unknown as Document;
};

// Every string the sample page of `file` renders, in document order, with the
// page line it comes from when that line is findable, so a failure names
// file:line. The whole document is walked (head and body), because a title, a
// meta description or a node referenced from the region is still read out; the
// sample selector only pins which page is asserted. `source` is the page text
// (default: read from disk) so a test can run the guard over a mutated copy
// without touching the committed page.
const sampleStrings = (file: string, source?: string): SampleString[] => {
  const html = source ?? read(path.join(DASH, file));
  expect(html, `${file} missing`).not.toBe('');
  const selector = SAMPLE_ROOT[file];
  expect(selector, `${file}: no sample region declared`).toBeTruthy();
  const doc = parsePage(html);
  const matches = Array.from(doc.querySelectorAll(selector));
  expect(
    matches.length,
    `${file}: "${selector}" matched ${matches.length} nodes, not one — a region selector that can match two is a hole`,
  ).toBe(1);
  const out: SampleString[] = [];
  // Collected during the walk and resolved after it: a `content: attr()`
  // reference is document-wide, and the script surface is compared as a list.
  const attrRefs = new Set<string>();
  const scripts: DeclaredScript[] = [];
  // Best effort: a decoded entity or a collapsed whitespace run is not verbatim
  // in the source, and then the file stands alone in the message.
  const lineOf = (value: string): number => {
    const at = html.indexOf(value);
    return at === -1 ? 0 : html.slice(0, at).split('\n').length;
  };
  const record = (raw: string): void => {
    // Exact trimmed text: whitespace runs become one space, every other
    // character is compared as rendered. A name is not made safe by wrapping the
    // line, and an entity spelling is simply the character it decodes to.
    const value = raw.replace(/\s+/g, ' ').trim();
    if (value) out.push({ value, line: lineOf(value) });
  };
  // One walk, applied at every level. `depth` counts frames, not elements: the
  // page is 0, its srcdoc is 1, that frame's srcdoc is 2. Past the cap the guard
  // fails instead of returning a partial list, because a silent stop is an
  // escape hatch for exactly the content that renders to a reader.
  const walk = (node: Node, depth: number): void => {
    if (node.nodeType === 3 /* text */) {
      record(node.nodeValue ?? '');
      return;
    }
    if (node.nodeType !== 1 /* element */) return;
    const element = node as Element;
    const name = element.localName.toLowerCase();
    // A script is code, and executing a page inside this guard would turn a
    // static check into a runtime with an unbounded covered surface. Its text is
    // therefore never walked; which scripts may exist is asserted after the walk.
    if (name === SCRIPT_TAG) {
      // The page's own scripts, by id and exact text. The text is what closes this
      // path: a script renders text the walk never sees, so rather than reading the
      // script the guard pins it, and every edit — including a name assembled from
      // pieces that a literal search would miss — shows up as a changed text. The
      // id is compared too, so a second script is named rather than merely counted.
      // Where a script sits is NOT compared: an unchanged script moved into a frame
      // still matches, and an unchanged script renders nothing new. A depth check
      // was written and dropped, because it would refuse that harmless case without
      // adding protection the text pin does not already give.
      scripts.push({
        id: element.getAttribute('id') ?? '',
        text: (element.textContent ?? '').trim(),
      });
      return;
    }
    if (name === 'style') {
      const css = element.textContent ?? '';
      for (const value of contentStrings(css)) record(value);
      for (const ref of contentAttrRefs(css)) attrRefs.add(ref);
      return;
    }
    // document.title is the page's own name and is shown in the tab, so it is
    // collected as one string rather than as whatever nodes it was parsed from.
    if (name === 'title') {
      record(element.textContent ?? '');
      return;
    }
    for (const attr of Array.from(element.attributes)) {
      const attrName = attr.name.toLowerCase();
      if (attrName === SRCDOC_ATTR) {
        if (!attr.value.trim()) continue;
        expect(
          depth + 1,
          `${file}:${lineOf(attr.value)}: srcdoc nested deeper than ` +
            `${MAX_SRCDOC_DEPTH} frames — raise MAX_SRCDOC_DEPTH deliberately, do not skip the frame`,
        ).toBeLessThanOrEqual(MAX_SRCDOC_DEPTH);
        walk(parsePage(attr.value).documentElement, depth + 1);
        continue;
      }
      // An inline style attribute is CSS, not a rendered string: only its
      // `content:` payloads are text.
      if (attrName === 'style') {
        for (const value of contentStrings(attr.value)) record(value);
        for (const ref of contentAttrRefs(attr.value)) attrRefs.add(ref);
        continue;
      }
      if (
        RENDERED_ATTRS.includes(attrName) ||
        attrName.startsWith('data-') ||
        (attrName === 'content' && name === 'meta')
      ) {
        record(attr.value);
      }
    }
    for (const child of Array.from(node.childNodes)) walk(child, depth);
  };
  expect(doc.documentElement, `${file}: parsed page has no document element`).toBeTruthy();
  walk(doc.documentElement, 0);
  // A page carries only the scripts it declares. A script that is added later is
  // exactly how text gets rendered without ever entering the walk, so the whole
  // list is compared rather than counted: the id names what changed.
  expect(
    scripts,
    `${file}: page carries ${scripts.map((s) => s.id || '(anonymous)').join(', ') || 'no scripts'}, ` +
      `declared ${SCRIPT_SURFACE[file].map((s) => s.id || '(anonymous)').join(', ')} — ` +
      'a script renders text this walk never sees, so id and exact text are compared',
  ).toEqual(SCRIPT_SURFACE[file]);
  // Resolved last, because a `content: attr()` reference is document-wide.
  for (const ref of attrRefs) {
    for (const element of Array.from(doc.querySelectorAll(`[${ref}]`))) {
      record(element.getAttribute(ref) ?? '');
    }
  }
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

  // The round-5 bypass: the region used to be a slice of the markup, so a
  // `</main>` written inside a quoted srcdoc attribute ended it, and everything
  // after that point rendered unguarded. The markup goes at the END of the
  // region so every declared string before it still renders — the old slice
  // therefore passed this page, which is the defect. A tree has no such seam.
  it('rejects an undeclared string after a `</main>` inside a quoted attribute', () => {
    const html = read(PAGE);
    const injected = html.replace(
      '</main>',
      `<iframe srcdoc="<div></main>Next plc</div>"></iframe>\n  <p>Next plc</p>\n</main>`,
    );
    expect(injected, 'injection point missing').not.toBe(html);
    const failures = undeclaredStrings('ui/reports.html', injected);
    expect(describeUndeclared(failures), 'a markup seam must not hide what follows it').toContain(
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

  // The parser decodes the entity before matching, so this is the reader's string
  // ("Ada Lovelace") that nobody declared — not a distinct escaped spelling.
  it('rejects a name behind an HTML entity, because it decodes to an undeclared string', () => {
    const html = read(PAGE);
    const injected = html.replace('</main>', '  <p>&#65;da Lovelace</p>\n</main>');
    expect(injected, 'injection point missing').not.toBe(html);
    const failures = undeclaredStrings('ui/reports.html', injected);
    expect(failures.length, 'an entity-encoded name must not pass').toBeGreaterThan(0);
  });
});
