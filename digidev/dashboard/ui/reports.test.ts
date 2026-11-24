// L? reports view tests — run from the clone/worktree root with vitest:
//   node_modules/.bin/vitest run digidev/dashboard/ui/reports.test.ts
//
// Contract (AUT-04a):
//   - a single self-contained page: no requests, no storage, no framework
//   - it is a SNAPSHOT of the end-of-day report, not a second renderer and
//     not a shell-out: no eod_report.py, no subprocess/child_process
//   - the committed content is an obviously fictional sample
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
