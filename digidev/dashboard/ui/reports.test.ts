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

const HERE = path.dirname(fileURLToPath(import.meta.url));
const DASH = path.dirname(HERE);
const REPO = path.resolve(DASH, '../..');
const PAGE = path.join(HERE, 'reports.html');
const TOKENS_CSS = path.join(DASH, 'theme', 'tokens.css');
const GITIGNORE = path.join(REPO, '.gitignore');
const LOCAL_COPY = 'digidev/dashboard/ui/reports.local.html';

const read = (p: string): string => (fs.existsSync(p) ? fs.readFileSync(p, 'utf8') : '');

const SECTION_HEADINGS = [
  'Shipped today',
  'RC1 burn-down',
  'Tracks',
  'Risks + blockers',
  'Lanes',
  'Decisions waiting on Chris',
  'Cost snapshot',
  'Dashboard snapshot',
];

describe('reports.html — end-of-day snapshot page', () => {
  it('exists as a single self-contained file with no network references', () => {
    const html = read(PAGE);
    expect(html, 'reports.html missing').not.toBe('');
    expect(html).toMatch(/^<!doctype html>/i);
    expect(html).not.toMatch(/https?:\/\//);
    expect(html).not.toMatch(
      /<link[^>]+href|<img|src\s*=\s*["']http|@import|url\(\s*["']?http/i,
    );
    expect(html).not.toMatch(/<script[^>]+\bsrc=/i);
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

  it('the local real copy is gitignored so private priorities cannot be committed', () => {
    const ignore = read(GITIGNORE);
    expect(ignore, '.gitignore missing').not.toBe('');
    const lines = ignore.split(/\r?\n/).map((l) => l.trim());
    expect(lines).toContain(LOCAL_COPY);
  });
});
