// L3 card + status-dot tests — run from the worktree (or clone) with:
//   node_modules/.bin/vitest run digidev/dashboard/ui/card.test.ts
// (vitest resolves from the digithings clone's node_modules.)
//
// Contract (leaves.md L3, design-spec §7 Card + Status dots):
//   - six card chrome states: default, hover, focus, open, awaiting, stored
//   - status dots: shape class + a visible word (never colour alone)
//   - forced-desaturated render still distinguishes dots by shape
//   - details toggles with Enter and Space; closed height ≥ 44px
//   - text contrast ≥ 4.6:1 in all 64 modes, including the pairs the card paints
//     (info on the open-PR chip, accent-text on the kicker, ink and mute on hover)
//   - no storage, no network on the page
import { describe, it, expect, beforeAll, afterAll } from 'vitest';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';
import {
  CARD_CHROME_STATES,
  DOT_KINDS,
  DOT_META,
  buildCardMarkup,
  type CardChrome,
  type DotKind,
} from './card';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const DASH = path.dirname(HERE);
const CARD_HTML = path.join(HERE, 'card.html');
const CARD_TS = path.join(HERE, 'card.ts');
const DOT_CSS = path.join(HERE, 'status-dot.css');
const TOKENS_CSS = path.join(DASH, 'theme', 'tokens.css');
const THEMES_JSON = path.join(DASH, 'theme', 'themes.generated.json');

const read = (p: string): string => (fs.existsSync(p) ? fs.readFileSync(p, 'utf8') : '');

// --- independent WCAG 2 contrast (same floor as L0: 4.6:1 text) ------------
const rgb = (hex: string): [number, number, number] => {
  const n = parseInt(hex.slice(1), 16);
  return [(n >> 16) & 255, (n >> 8) & 255, n & 255];
};
const lum = (hex: string): number => {
  const [r, g, b] = rgb(hex).map((v) => {
    v /= 255;
    return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4;
  });
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
};
const contrast = (a: string, b: string): number => {
  const l1 = lum(a);
  const l2 = lum(b);
  return (Math.max(l1, l2) + 0.05) / (Math.min(l1, l2) + 0.05);
};

describe('card.ts — status meta and markup contract', () => {
  it('exports the five status dots with shape class and visible word', () => {
    expect(DOT_KINDS).toEqual(['running', 'idle', 'awaiting', 'review', 'failed']);
    expect(DOT_META.running).toEqual({ shapeClass: 'run', word: 'running' });
    expect(DOT_META.idle).toEqual({ shapeClass: 'idle', word: 'idle' });
    expect(DOT_META.awaiting).toEqual({ shapeClass: 'await', word: 'awaiting you' });
    expect(DOT_META.review).toEqual({ shapeClass: 'rev', word: 'in review' });
    expect(DOT_META.failed).toEqual({ shapeClass: 'fail', word: 'failed' });
  });

  it('lists the six card chrome states', () => {
    expect(CARD_CHROME_STATES).toEqual([
      'default',
      'hover',
      'focus',
      'open',
      'awaiting',
      'stored',
    ]);
  });

  it.each(DOT_KINDS)('buildCardMarkup(%s) carries shape class and the visible word', (kind) => {
    const html = buildCardMarkup({
      id: `id-${kind}`,
      title: `Title for ${kind}`,
      ref: 'lane#1',
      age: '1h',
      status: kind,
      tag: kind === 'awaiting' ? { kind: 'awaiting', label: 'awaiting you' } : undefined,
      worker: 't3',
      next: 'Do the next thing.',
      owner: 'you',
      updated: '1h ago',
    });
    expect(html, 'markup missing').not.toBe('');
    // The id is never the heading — title is the visible heading text.
    expect(html).toContain('Title for ' + kind);
    expect(html).not.toMatch(new RegExp(`<[^>]+>\\s*id-${kind}\\s*<`));
    expect(html).toContain(`class="dot ${DOT_META[kind].shapeClass}"`);
    expect(html).toMatch(
      new RegExp(`st-word[^>]*>\\s*${DOT_META[kind].word.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}\\s*<`),
    );
    expect(html).toContain('lane#1 · 1h');
    expect(html).toMatch(/<details[^>]*class="[^"]*card/);
  });

  it('awaiting markup uses the warn tag plus the diamond shape', () => {
    const html = buildCardMarkup({
      id: 'a1',
      title: 'Approve plans',
      ref: 'digichat#101',
      age: '1d',
      status: 'awaiting',
      tag: { kind: 'awaiting', label: 'awaiting you' },
      worker: 'glm',
      next: 'Approve.',
      owner: 'you',
      updated: '1d ago',
    });
    expect(html).toContain('class="dot await"');
    expect(html).toMatch(/chip[^"]*aw/);
    expect(html).toContain('awaiting you');
  });

  it('stored markup says there is no live thread read in the body', () => {
    const html = buildCardMarkup({
      id: 's1',
      title: 'Dashboard redesign, design only',
      ref: 'workspace',
      age: '20m',
      status: 'idle',
      stored: true,
      worker: 'claude-code',
      next: 'Show the mocks.',
      owner: 'claude-code',
      updated: '20m ago',
    });
    expect(html).toMatch(/data-stored|class="[^"]*stored/);
    expect(html.toLowerCase()).toContain('no live thread read');
  });
});

describe('no storage, no network, sources present', () => {
  it('owned sources never touch storage', () => {
    for (const p of [CARD_HTML, CARD_TS, DOT_CSS]) {
      const src = read(p);
      expect(src, `${path.basename(p)} missing`).not.toBe('');
      expect(src, `${path.basename(p)} mentions a storage API`).not.toMatch(
        /localStorage|sessionStorage|indexedDB/,
      );
    }
  });

  it('card.html makes no network references', () => {
    const html = read(CARD_HTML);
    expect(html, 'card.html missing').not.toBe('');
    expect(html).not.toMatch(/https?:\/\//);
    expect(html).not.toMatch(/<link[^>]+href|<img|src\s*=\s*["']http|@import|url\(\s*["']?http/i);
  });

  it('status-dot.css defines the five shape classes (not colour alone)', () => {
    const css = read(DOT_CSS);
    expect(css, 'status-dot.css missing').not.toBe('');
    for (const cls of ['run', 'idle', 'await', 'rev', 'fail']) {
      expect(css).toMatch(new RegExp(`\\.dot\\.${cls}\\b`));
    }
    // Shapes: filled circle, hollow circle, diamond, hollow square, filled square.
    expect(css).toMatch(/border-radius:\s*50%/); // circles
    expect(css).toMatch(/rotate\(45deg\)/); // diamond
    expect(css).toMatch(/\.dot\.rev[\s\S]*border-radius:\s*0/);
    expect(css).toMatch(/\.dot\.fail[\s\S]*border-radius:\s*0/);
    expect(css).toMatch(/\.dot\.idle[\s\S]*background:\s*transparent/);
    expect(css).toMatch(/\.dot\.rev[\s\S]*background:\s*transparent/);
  });

  it('card.html inlines status-dot.css and the 15 L0 tokens', () => {
    const html = read(CARD_HTML);
    const css = read(DOT_CSS);
    const tokens = read(TOKENS_CSS);
    expect(html, 'card.html missing').not.toBe('');
    expect(css, 'status-dot.css missing').not.toBe('');
    expect(tokens, 'tokens.css missing').not.toBe('');
    // Compact form of the dot rules must appear (whitespace-insensitive).
    const compact = (s: string) => s.replace(/\s+/g, '');
    expect(compact(html)).toContain(compact(css.replace(/\/\*[\s\S]*?\*\//g, '')));
    const pairs = (src: string) => {
      const out: Record<string, string> = {};
      for (const m of src.matchAll(/--([\w-]+):\s*(#[0-9a-fA-F]{6})/g)) out[m[1]] = m[2].toLowerCase();
      return out;
    };
    const rootBlock = html.match(/:root\s*{[^}]*}/)?.[0] ?? '';
    expect(pairs(rootBlock)).toEqual(pairs(tokens));
  });
});

describe('text contrast 4.6:1 across all 64 modes', () => {
  it('card text meets 4.6:1 in every mode, including chip info, accent-text, and hover', () => {
    const gen = JSON.parse(read(THEMES_JSON) || '{}');
    expect(gen.themes, 'themes.generated.json missing').toBeTruthy();
    expect(gen.themes).toHaveLength(64);
    const fails: string[] = [];
    for (const th of gen.themes) {
      // Grounds the card actually paints:
      //   title ink and sub/status-word mute on bg, and on surface while hovered
      //   open-PR chip (--info) on bg, and on surface while that summary is hovered
      //   kicker (--accent-text) on bg; the focus ring is an outline, not text
      //   awaiting chip (--warn) and soft notes on bg and surface
      //   the hover fill is --surface plus a --edge border, so no text is painted
      //   on --surface-2 any more (ink/mute there were under the 4.6 floor)
      const pairs: ReadonlyArray<readonly [string, string, string, string]> = [
        ['ink', th.ink, 'bg', th.bg],
        ['mute', th.mute, 'bg', th.bg],
        ['soft', th.soft, 'bg', th.bg],
        ['warn', th.warn, 'bg', th.bg],
        ['info', th.info, 'bg', th.bg],
        ['accent-text', th.accentText, 'bg', th.bg],
        ['ink', th.ink, 'surface', th.surface],
        ['mute', th.mute, 'surface', th.surface],
        ['soft', th.soft, 'surface', th.surface],
        ['warn', th.warn, 'surface', th.surface],
        ['info', th.info, 'surface', th.surface],
      ];
      for (const [fgName, fg, bgName, bg] of pairs) {
        const ratio = contrast(fg, bg);
        if (ratio < 4.6) {
          fails.push(`${th.id}: ${fgName} on ${bgName} = ${ratio.toFixed(2)}`);
        }
      }
    }
    expect(fails, fails.join('\n')).toEqual([]);
  });
});

describe('Playwright — six states, shapes under desaturation, keyboard, height', () => {
  const CACHE = path.join(os.homedir(), 'Library/Caches/ms-playwright');
  const discoverExec = (): string => {
    const found = fs
      .readdirSync(CACHE)
      .filter((d) => d.startsWith('chromium_headless_shell-'))
      .map((d) =>
        path.join(CACHE, d, 'chrome-headless-shell-mac-arm64', 'chrome-headless-shell'),
      )
      .filter((p) => fs.existsSync(p))
      .sort();
    return found.length
      ? found[found.length - 1]
      : path.join(
          CACHE,
          'chromium_headless_shell-1254/chrome-headless-shell-mac-arm64/chrome-headless-shell',
        );
  };
  const EXEC = discoverExec();
  const URL = pathToFileURL(CARD_HTML).href;
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  let browser: any;
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  const newPage = async (opts: Record<string, unknown> = {}): Promise<any> => {
    const ctx = await browser.newContext({
      viewport: { width: 1440, height: 900 },
      colorScheme: 'dark',
      ...opts,
    });
    const page = await ctx.newPage();
    const net: string[] = [];
    page.on('request', (r: { url: () => string }) => {
      if (/^https?:/.test(r.url())) net.push(r.url());
    });
    page.net = net;
    return page;
  };

  beforeAll(async () => {
    expect(read(CARD_HTML), 'card.html must exist for Playwright tests').not.toBe('');
    const { chromium } = await import('playwright');
    browser = await chromium.launch({ executablePath: EXEC, headless: true });
  }, 60000);
  afterAll(async () => {
    await browser?.close();
  });

  it('the six chrome states render with shape class and a painted status word', async () => {
    const page = await newPage();
    await page.goto(URL);
    const states = await page.evaluate((chrome: CardChrome[]) => {
      return chrome.map((name) => {
        const card = document.querySelector(`[data-chrome="${name}"]`) as HTMLElement | null;
        if (!card) return { name, missing: true };
        const dot = card.querySelector('.dot') as HTMLElement | null;
        const word = (card.querySelector('.st-word')?.textContent ?? '').trim();
        const shape = [...(dot?.classList ?? [])].filter((c) => c !== 'dot')[0] ?? null;
        return {
          name,
          missing: false,
          shape,
          word,
          open: (card as HTMLDetailsElement).open === true,
          hasAwaitChip: !!card.querySelector('.chip.aw'),
          stored: card.hasAttribute('data-stored') || card.classList.contains('stored'),
          body: (card.querySelector('.body')?.textContent ?? '').toLowerCase(),
        };
      });
    }, CARD_CHROME_STATES as CardChrome[]);

    for (const s of states) {
      expect(s.missing, `chrome state ${s.name} missing from card.html`).toBe(false);
      expect(s.shape, `${s.name} needs a shape class`).toBeTruthy();
      expect(s.word, `${s.name} needs a visible status word`).toBeTruthy();
    }
    const by = Object.fromEntries(states.map((s) => [s.name, s]));
    expect(by.open.open).toBe(true);
    expect(by.awaiting.shape).toBe('await');
    expect(by.awaiting.word.toLowerCase()).toContain('awaiting');
    expect(by.awaiting.hasAwaitChip).toBe(true);
    expect(by.stored.stored).toBe(true);
    expect(by.stored.body).toContain('no live thread read');

    // Every card, including the five dot samples (failed lives only there).
    // A clipped .sr box is 1px and fails; textContent alone does not.
    const words = page.locator('.card .st-word');
    expect(await words.count()).toBe(11);
    const painted: string[] = [];
    for (let i = 0; i < 11; i++) {
      const loc = words.nth(i);
      const text = ((await loc.textContent()) ?? '').trim();
      const box = await loc.boundingBox();
      const clip = await loc.evaluate((el) => getComputedStyle(el).clip);
      expect(text, 'status word').not.toBe('');
      expect(box, `${text} has no rendered box`).not.toBeNull();
      expect(box!.width, `${text} width`).toBeGreaterThan(1);
      expect(box!.height, `${text} height`).toBeGreaterThan(1);
      expect(clip, `${text} is clipped`).toBe('auto');
      painted.push(text);
    }
    expect(painted).toEqual(
      expect.arrayContaining(['running', 'idle', 'awaiting you', 'in review', 'failed']),
    );

    expect(page.net).toEqual([]);
    await page.context().close();
  }, 30000);

  it('forced-desaturated render still distinguishes status dots by shape', async () => {
    const page = await newPage();
    await page.goto(URL);
    // Strip colour: grayscale + force equal border/background colours so only
    // geometry (radius, transform, fill vs hollow) remains.
    const signatures = await page.evaluate((kinds: DotKind[]) => {
      const root = document.documentElement;
      root.style.filter = 'grayscale(1)';
      root.style.setProperty('--ok', '#888888');
      root.style.setProperty('--warn', '#888888');
      root.style.setProperty('--info', '#888888');
      root.style.setProperty('--danger', '#888888');
      root.style.setProperty('--mute', '#888888');
      const out: Record<string, string> = {};
      for (const kind of kinds) {
        const el = document.querySelector(`[data-dot="${kind}"] .dot`) as HTMLElement | null;
        if (!el) {
          out[kind] = 'MISSING';
          continue;
        }
        const cs = getComputedStyle(el);
        // Geometry fingerprint — independent of hue.
        out[kind] = [
          cs.borderRadius,
          cs.transform,
          cs.backgroundColor === 'rgba(0, 0, 0, 0)' || cs.backgroundColor === 'transparent'
            ? 'hollow'
            : 'filled',
          cs.width,
          cs.height,
        ].join('|');
      }
      return out;
    }, DOT_KINDS as DotKind[]);

    for (const kind of DOT_KINDS) {
      expect(signatures[kind], `${kind} dot missing`).not.toBe('MISSING');
      expect(signatures[kind]).toBeTruthy();
    }
    // All five shapes must be pairwise distinct under desaturation.
    const vals = DOT_KINDS.map((k) => signatures[k]);
    expect(new Set(vals).size, `shapes collided: ${JSON.stringify(signatures)}`).toBe(5);
    await page.context().close();
  }, 30000);

  it('Enter and Space toggle the details; closed height is at least 44px', async () => {
    const page = await newPage();
    await page.goto(URL);
    const card = page.locator('[data-chrome="default"]');
    const summary = card.locator('summary');
    const closedH = await card.evaluate((el) => el.getBoundingClientRect().height);
    expect(closedH).toBeGreaterThanOrEqual(44);

    await summary.focus();
    expect(await card.evaluate((el) => (el as HTMLDetailsElement).open)).toBe(false);
    await page.keyboard.press('Enter');
    expect(await card.evaluate((el) => (el as HTMLDetailsElement).open)).toBe(true);
    await page.keyboard.press('Enter');
    expect(await card.evaluate((el) => (el as HTMLDetailsElement).open)).toBe(false);
    await page.keyboard.press(' ');
    expect(await card.evaluate((el) => (el as HTMLDetailsElement).open)).toBe(true);
    await page.keyboard.press(' ');
    expect(await card.evaluate((el) => (el as HTMLDetailsElement).open)).toBe(false);

    // Title is the heading text; the id attribute/value is never shown as the title.
    const titleText = await card.locator('.t').textContent();
    const idAttr = await card.getAttribute('data-id');
    expect(titleText?.trim().length).toBeGreaterThan(0);
    expect(titleText?.trim()).not.toBe(idAttr);
    expect(page.net).toEqual([]);
    await page.context().close();
  }, 30000);

  it('row anatomy: title on row 1; ref · age on row 2; tag right-aligned', async () => {
    const page = await newPage();
    await page.goto(URL);
    const layout = await page.evaluate(() => {
      const card = document.querySelector('[data-chrome="awaiting"]') as HTMLElement;
      const t = card.querySelector('.t')!.getBoundingClientRect();
      const sub = card.querySelector('.sub')!.getBoundingClientRect();
      const chip = card.querySelector('.chip')!.getBoundingClientRect();
      const summary = card.querySelector('summary')!.getBoundingClientRect();
      return {
        titleTop: Math.round(t.top),
        subTop: Math.round(sub.top),
        chipTop: Math.round(chip.top),
        chipRight: Math.round(chip.right),
        summaryRight: Math.round(summary.right),
        subLeft: Math.round(sub.left),
        chipLeft: Math.round(chip.left),
      };
    });
    expect(layout.subTop).toBeGreaterThan(layout.titleTop);
    expect(layout.chipTop).toBe(layout.subTop);
    expect(layout.chipLeft).toBeGreaterThan(layout.subLeft);
    expect(layout.summaryRight - layout.chipRight).toBeLessThanOrEqual(16);
    await page.context().close();
  }, 30000);

  it('at 390px the awaiting card keeps the full title and age, word and chip', async () => {
    const page = await newPage({ viewport: { width: 390, height: 900 } });
    await page.goto(URL);
    const m = await page.evaluate(() => {
      const card = document.querySelector('[data-chrome="awaiting"]') as HTMLElement;
      const t = card.querySelector('.t') as HTMLElement;
      const sub = card.querySelector('.sub') as HTMLElement;
      const chip = card.querySelector('.chip.aw') as HTMLElement;
      // textContent survives clipping, so also require the box to fit its text.
      const fits = (el: HTMLElement) => el.scrollWidth <= el.clientWidth;
      const painted = (el: HTMLElement) => {
        const box = el.getBoundingClientRect();
        return box.width > 1 && box.height > 1 && getComputedStyle(el).clip === 'auto';
      };
      const words = [...document.querySelectorAll('.card .st-word')].map((el) =>
        painted(el as HTMLElement),
      );
      return {
        title: (t.textContent ?? '').trim(),
        titleFits: fits(t),
        subText: (sub.textContent ?? '').trim(),
        subFits: fits(sub),
        chipPainted: painted(chip),
        wordsPainted: words,
      };
    });
    // Full title, not "Approve studio and voice p…" (review delta-9d50163 #1).
    expect(m.title).toBe('Approve studio and voice plans');
    expect(m.titleFits, 'awaiting title is ellipsized at 390px').toBe(true);
    // Full age "1d 12h", not "1c"; the sub must not overflow or ellipsize it.
    expect(m.subText).toContain('1d 12h');
    expect(m.subFits, 'awaiting sub overflows at 390px').toBe(true);
    expect(m.chipPainted, 'warn chip must stay painted at 390px').toBe(true);
    expect(m.wordsPainted).toHaveLength(11);
    expect(m.wordsPainted.every(Boolean), 'every status word stays painted at 390px').toBe(true);
    expect(page.net).toEqual([]);
    await page.context().close();
  }, 30000);
});
