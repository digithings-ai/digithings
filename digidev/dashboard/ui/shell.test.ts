// L1 shell tests — run from the repo root (or this worktree) with vitest:
//   node_modules/.bin/vitest run digidev/dashboard/ui/shell.test.ts
// (vitest resolves from the digithings clone's node_modules; no config needed.)
//
// Three groups, per the L1 leaf contract:
//   1. key-handler unit tests against keys.ts (ignored while typing, ignored
//      with modifiers, every mapped key fires its action),
//   2. a no-storage test (the page source must not mention localStorage,
//      sessionStorage or indexedDB) plus source-consistency pins,
//   3. a Playwright tab-order test pinning design-spec section 9.
//
// shell.html is a single file (0 requests, design-spec 11): its two inline
// scripts are GENERATED from keys.ts and shell.ts, and its palette block is
// GENERATED from theme/themes.generated.json. The consistency tests below
// regenerate all three and compare, so the .ts sources stay canonical.
import { describe, it, expect, beforeAll, afterAll } from 'vitest';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { transformSync, buildSync } from 'esbuild';
import {
  KEY_ACTIONS,
  TYPING_SELECTOR,
  isTypingTarget,
  resolveKey,
  createKeyDispatcher,
  type KeyAction,
  type KeyEventLike,
} from './keys';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const DASH = path.dirname(HERE);
const REPO = path.resolve(DASH, '../..');
const SHELL_HTML = path.join(HERE, 'shell.html');
const SHELL_TS = path.join(HERE, 'shell.ts');
const KEYS_TS = path.join(HERE, 'keys.ts');
const TOKENS_CSS = path.join(DASH, 'theme', 'tokens.css');
const THEMES_JSON = path.join(DASH, 'theme', 'themes.generated.json');
const KIT = path.join(REPO, 'packages', 'ui', 'src', 'hero-banner');

const read = (p: string): string => (fs.existsSync(p) ? fs.readFileSync(p, 'utf8') : '');
const ts = (code: string): string => transformSync(code, { loader: 'ts' }).code.trim();

// A fake keyboard event target. `typing` and `inPopover` drive matches/closest.
function fakeTarget(opts: { typing?: boolean; inPopover?: boolean } = {}) {
  const calls = { blurred: 0 };
  return {
    calls,
    matches: (sel: string) => (opts.typing ? sel === TYPING_SELECTOR : false),
    closest: (sel: string) => (opts.inPopover && sel === '[popover]' ? {} : null),
    blur: () => {
      calls.blurred += 1;
    },
  };
}
function fakeEvent(key: string, extra: Partial<KeyEventLike> = {}): KeyEventLike {
  return { key, target: fakeTarget(), preventDefault: () => {}, ...extra };
}
const ALL_ACTIONS = Object.values(KEY_ACTIONS) as KeyAction[];
function spyDispatcher() {
  const d = createKeyDispatcher();
  const fired: KeyAction[] = [];
  const prevented: string[] = [];
  for (const a of ALL_ACTIONS) d.register(a, () => fired.push(a));
  return { d, fired, prevented };
}

describe('keys.ts — the single-key map (design-spec 9)', () => {
  it('maps exactly the 9 keys t T j k [ ] a / ? (D3: no page keys for pages that do not exist)', () => {
    expect(Object.keys(KEY_ACTIONS).sort()).toEqual(
      ['t', 'T', 'j', 'k', '[', ']', 'a', '/', '?'].sort(),
    );
    expect(KEY_ACTIONS['t']).toBe('theme:open');
    expect(KEY_ACTIONS['T']).toBe('theme:next');
    expect(KEY_ACTIONS['j']).toBe('card:next');
    expect(KEY_ACTIONS['k']).toBe('card:prev');
    expect(KEY_ACTIONS['[']).toBe('lane:prev');
    expect(KEY_ACTIONS[']']).toBe('lane:next');
    expect(KEY_ACTIONS['a']).toBe('filter:awaiting');
    expect(KEY_ACTIONS['/']).toBe('search:focus');
    expect(KEY_ACTIONS['?']).toBe('help:toggle');
  });

  it.each(Object.entries(KEY_ACTIONS))('key "%s" fires %s and nothing else', (key, action) => {
    const { d, fired } = spyDispatcher();
    const e = fakeEvent(key);
    let prevented = 0;
    e.preventDefault = () => {
      prevented += 1;
    };
    expect(d.handle(e)).toBe(true);
    expect(fired).toEqual([action]);
    expect(prevented).toBe(1);
  });

  it('typing selector covers input, textarea and select', () => {
    expect(TYPING_SELECTOR).toContain('input');
    expect(TYPING_SELECTOR).toContain('textarea');
    expect(TYPING_SELECTOR).toContain('select');
    expect(isTypingTarget(fakeTarget({ typing: true }))).toBe(true);
    expect(isTypingTarget(fakeTarget())).toBe(false);
    expect(isTypingTarget(null)).toBe(false);
  });

  it.each(['input', 'textarea'])('ignores every mapped key while typing in a %s', (kind) => {
    const { d, fired } = spyDispatcher();
    // A target whose matches() answers true for the typing selector.
    const target = { ...fakeTarget({ typing: true }), kind };
    for (const key of Object.keys(KEY_ACTIONS)) {
      expect(d.handle(fakeEvent(key, { target }))).toBe(false);
    }
    expect(fired).toEqual([]);
  });

  it.each(['metaKey', 'ctrlKey', 'altKey'] as const)('ignores keys with %s held', (mod) => {
    const { d, fired } = spyDispatcher();
    for (const key of Object.keys(KEY_ACTIONS)) {
      expect(d.handle(fakeEvent(key, { [mod]: true }))).toBe(false);
    }
    expect(fired).toEqual([]);
  });

  it('shift alone is not a modifier (T and ? need it)', () => {
    const { d, fired } = spyDispatcher();
    expect(d.handle(fakeEvent('T', { shiftKey: true } as Partial<KeyEventLike>))).toBe(true);
    expect(d.handle(fakeEvent('?', { shiftKey: true } as Partial<KeyEventLike>))).toBe(true);
    expect(fired).toEqual(['theme:next', 'help:toggle']);
  });

  it('Escape while typing blurs the field instead of firing an action', () => {
    const { d, fired } = spyDispatcher();
    const target = fakeTarget({ typing: true });
    expect(d.handle(fakeEvent('Escape', { target }))).toBe(true);
    expect(target.calls.blurred).toBe(1);
    expect(fired).toEqual([]);
  });

  it('ignores unmapped keys and keys inside a popover', () => {
    const { d, fired } = spyDispatcher();
    expect(d.handle(fakeEvent('x'))).toBe(false);
    expect(d.handle(fakeEvent('ArrowDown'))).toBe(false);
    expect(d.handle(fakeEvent('Escape'))).toBe(false);
    expect(d.handle(fakeEvent('1', { target: fakeTarget({ inPopover: true }) }))).toBe(false);
    expect(fired).toEqual([]);
    expect(resolveKey(fakeEvent('1', { target: fakeTarget({ inPopover: true }) }))).toBeNull();
  });

  it('returns false for an action no page has registered', () => {
    const d = createKeyDispatcher();
    d.register('help:toggle', () => {});
    expect(d.handle(fakeEvent('j'))).toBe(false);
    expect(d.handle(fakeEvent('?'))).toBe(true);
  });
});

describe('no storage, no requests, sources stay canonical', () => {
  it('page source never touches storage', () => {
    for (const p of [SHELL_HTML, SHELL_TS, KEYS_TS]) {
      const src = read(p);
      expect(src, `${path.basename(p)} missing`).not.toBe('');
      expect(src, `${path.basename(p)} mentions a storage API`).not.toMatch(
        /localStorage|sessionStorage|indexedDB/,
      );
    }
  });

  it('page makes no network references (no http/https URLs, no external assets)', () => {
    const html = read(SHELL_HTML);
    expect(html, 'shell.html missing').not.toBe('');
    expect(html).not.toMatch(/https?:\/\//);
    expect(html).not.toMatch(/<link[^>]+href|<img|src\s*=\s*["']http|@import|url\(\s*["']?http/i);
  });

  it('every nav target in the shell exists on disk (D3 durable fix)', () => {
    const html = read(SHELL_HTML);
    const src = read(SHELL_TS);
    expect(html, 'shell.html missing').not.toBe('');
    const anchors = [...html.matchAll(/<a\b[^>]*>/g)]
      .map((m) => m[0])
      .filter((tag) => /\bdata-nav\b/.test(tag));
    const hrefs = anchors.map((tag) => tag.match(/\bhref="([^"]+)"/)?.[1] ?? '');
    expect(hrefs.every(Boolean), 'a data-nav anchor has no href').toBe(true);
    // Key-driven navigation is navigation too: no key may point at a dead page.
    const keyTargets = [
      ...html.matchAll(/navigate\(["']([^"']+\.html)["']\)/g),
      ...src.matchAll(/navigate\(['"]([^'"]+\.html)['"]\)/g),
    ].map((m) => m[1]);
    const targets = [...hrefs, ...keyTargets];
    expect(targets.length, 'no nav target to verify').toBeGreaterThan(0);
    const missing = targets
      .map((t) => t.split(/[?#]/)[0])
      .filter((t) => !fs.existsSync(path.join(HERE, t)));
    expect(missing, `nav targets not on disk: ${missing.join(', ')}`).toEqual([]);
  });

  it('links to the reports page, the one real page besides the shell (D3)', () => {
    const html = read(SHELL_HTML);
    expect(html, 'shell.html missing').not.toBe('');
    const hrefs = [...html.matchAll(/<a\b[^>]*>/g)]
      .map((m) => m[0])
      .filter((tag) => /\bdata-nav\b/.test(tag))
      .map((tag) => tag.match(/\bhref="([^"]+)"/)?.[1] ?? '');
    expect(hrefs).toContain('reports.html');
  });

  it('inline :root carries exactly the 15 L0 tokens from tokens.css', () => {
    const css = read(TOKENS_CSS);
    const html = read(SHELL_HTML);
    expect(css, 'tokens.css missing').not.toBe('');
    expect(html, 'shell.html missing').not.toBe('');
    const pairs = (src: string) => {
      const out: Record<string, string> = {};
      for (const m of src.matchAll(/--([\w-]+):\s*(#[0-9a-fA-F]{6})/g)) out[m[1]] = m[2].toLowerCase();
      return out;
    };
    const rootBlock = html.match(/:root\s*{[^}]*}/)?.[0] ?? '';
    expect(pairs(rootBlock)).toEqual(pairs(css));
    expect(Object.keys(pairs(rootBlock))).toHaveLength(15);
  });

  it('palette block is the compact form of themes.generated.json (64 modes)', () => {
    const html = read(SHELL_HTML);
    const gen = JSON.parse(read(THEMES_JSON) || '{}');
    expect(gen.themes, 'themes.generated.json missing').toBeTruthy();
    const block = html.match(/<script id="palette-data" type="application\/json">([\s\S]*?)<\/script>/);
    expect(block, 'palette-data block missing').toBeTruthy();
    const order = ['bg', 'surface', 'surface2', 'hair', 'edge', 'ink', 'soft', 'mute', 'accent', 'accentText', 'onAccent', 'ok', 'warn', 'info', 'danger'];
    const t: Record<string, string> = {};
    const n: Record<string, number> = {};
    for (const th of gen.themes) {
      t[th.id] = order.map((k) => th[k].replace('#', '')).join('');
      n[th.id] = th.adjusted.length;
    }
    expect(Object.keys(t)).toHaveLength(64);
    expect(JSON.parse(block![1])).toEqual({ t, n });
  });

  it('inline scripts are exactly the compiled keys.ts + shell.ts sections', () => {
    const html = read(SHELL_HTML);
    const shellSrc = read(SHELL_TS);
    const keysSrc = read(KEYS_TS);
    expect(shellSrc, 'shell.ts missing').not.toBe('');
    expect(keysSrc, 'keys.ts missing').not.toBe('');
    const HEAD = '// ===== inline: head =====';
    const BODY = '// ===== inline: body =====';
    const headSrc = shellSrc.slice(shellSrc.indexOf(HEAD) + HEAD.length, shellSrc.indexOf(BODY));
    const bodySrc = shellSrc.slice(shellSrc.indexOf(BODY) + BODY.length);
    expect(headSrc.trim().length, 'head section marker missing').toBeGreaterThan(0);
    expect(bodySrc.trim().length, 'body section marker missing').toBeGreaterThan(0);
    const grab = (id: string) => {
      const m = html.match(new RegExp(`<script id="${id}">([\\s\\S]*?)</script>`));
      expect(m, `${id} script missing`).toBeTruthy();
      return m![1].trim();
    };
    // keys.ts is an ES module; inline it without the export keywords.
    const keysJs = ts(keysSrc).replace(/^export /gm, '');
    expect(grab('shell-head')).toBe(ts(headSrc));
    expect(grab('shell-body')).toBe((keysJs + '\n' + ts(bodySrc)).trim());
  });

  it('wordmark is the kit hero-banner DIGIDEV still frame', () => {
    const html = read(SHELL_HTML);
    expect(html, 'shell.html missing').not.toBe('');
    // Render the settled frame straight from the kit (no React, no canvas).
    const res = buildSync({
      stdin: {
        contents:
          `import { DIGIDEV } from ${JSON.stringify(path.join(KIT, 'definitions', 'index.ts'))};` +
          `import { settledSvg } from ${JSON.stringify(path.join(KIT, 'ssr.ts'))};` +
          `export const svg = settledSvg(DIGIDEV);`,
        resolveDir: HERE,
        loader: 'ts',
      },
      bundle: true,
      format: 'cjs',
      platform: 'node',
      write: false,
      logLevel: 'silent',
    });
    const mod = { exports: {} as { svg: string } };
    new Function('module', 'exports', res.outputFiles[0].text)(mod, mod.exports);
    const kitPath = mod.exports.svg.match(/<path d="([^"]+)"/)?.[1];
    const kitBox = mod.exports.svg.match(/viewBox="([^"]+)"/)?.[1];
    expect(kitPath, 'kit settled frame has a path').toBeTruthy();
    const brand = html.match(/<a class="brand"[\s\S]*?<\/a>/)?.[0] ?? '';
    expect(brand, 'brand link missing').not.toBe('');
    expect(brand).toContain('aria-label="digidev"');
    expect(brand.match(/viewBox="([^"]+)"/)?.[1]).toBe(kitBox);
    expect(brand.match(/<path d="([^"]+)"/)?.[1]).toBe(kitPath);
    expect(brand).toContain('fill="currentColor"');
  });
});

describe('Playwright — tab order pins design-spec 9, shell behaviour', () => {
  // design-spec 9 focus order: Skip to content, digidev, Reports, Theme.
  // The shell owns those four stops; everything else belongs to a leaf page.
  // Any cached headless-shell build works; the newest wins. The pinned
  // revision below is only the fallback when discovery finds nothing, so a
  // Playwright cache update does not break this suite (L1 review medium).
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
    return found.length ? found[found.length - 1] : path.join(
      CACHE,
      'chromium_headless_shell-1254/chrome-headless-shell-mac-arm64/chrome-headless-shell',
    );
  };
  const EXEC = discoverExec();
  const URL = pathToFileURL(SHELL_HTML).href;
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
    const { chromium } = await import('playwright');
    browser = await chromium.launch({ executablePath: EXEC, headless: true });
  }, 60000);
  afterAll(async () => {
    await browser?.close();
  });

  it('tab order is skip, digidev, Reports, Theme — then leaves the shell', async () => {
    const page = await newPage();
    await page.goto(URL);
    const stops: { text: string; label: string | null }[] = [];
    for (let i = 0; i < 5; i += 1) {
      await page.keyboard.press('Tab');
      stops.push(
        await page.evaluate(() => {
          const a = document.activeElement as HTMLElement;
          return { text: (a.textContent ?? '').trim(), label: a.getAttribute('aria-label') };
        }),
      );
    }
    expect(stops[0].text).toBe('Skip to content');
    expect(stops[1].label ?? stops[1].text).toBe('digidev');
    expect(stops[2].text).toBe('Reports');
    expect(stops[3].label).toMatch(/^Theme/);
    // Exactly four shell stops (D3 removed the three dead page tabs and the
    // awaiting badge stopped being a link; the Reports entry is the one real
    // page the shell can reach); the fifth Tab leaves the shell.
    const tabbable = await page.evaluate(
      () => document.querySelectorAll('a[href],button,input,select,textarea,[tabindex]:not([tabindex="-1"])').length,
    );
    expect(tabbable).toBe(4);
    expect(stops[4].label).toBeNull();
    expect(await page.evaluate(() => document.activeElement?.tagName)).toBe('BODY');
    expect(page.net).toEqual([]);
    await page.context().close();
  }, 30000);

  it('skip link lands on main; landmarks and one h1 are present', async () => {
    const page = await newPage();
    await page.goto(URL);
    await page.keyboard.press('Tab');
    await page.keyboard.press('Enter');
    const focused = await page.evaluate(() => document.activeElement?.id);
    expect(focused).toBe('main');
    const structure = await page.evaluate(() => ({
      header: document.querySelectorAll('header').length,
      nav: document.querySelector('nav[aria-label="Pages"]') !== null,
      main: document.querySelectorAll('main#main').length,
      h1: document.querySelectorAll('h1').length,
    }));
    // D3: the Pages nav is gone with its three dead entries, so no nav landmark.
    expect(structure).toEqual({ header: 1, nav: false, main: 1, h1: 1 });
    await page.context().close();
  }, 30000);

  it('?theme= applies the mode and nav links carry it', async () => {
    const page = await newPage();
    await page.goto(URL + '?theme=tokyonight-dark');
    const state = await page.evaluate(() => ({
      theme: document.documentElement.dataset.theme,
      bg: getComputedStyle(document.documentElement).getPropertyValue('--bg').trim(),
      hrefs: [...document.querySelectorAll('a[data-nav]')].map((a) => a.getAttribute('href')),
    }));
    expect(state.theme).toBe('tokyonight-dark');
    expect(state.bg.toLowerCase()).toBe('#1a1b26');
    // D3: only the wordmark and the Reports entry are data-nav links.
    expect(state.hrefs.length).toBe(2);
    expect(state.hrefs.some((h) => h.startsWith('reports.html?'))).toBe(true);
    for (const href of state.hrefs) expect(href).toContain('theme=tokyonight-dark');
    await page.context().close();
  }, 30000);

  it('a stale ?theme= falls back to the prefers-color-scheme default', async () => {
    const dark = await newPage();
    await dark.goto(URL + '?theme=not-a-theme');
    expect(await dark.evaluate(() => document.documentElement.dataset.theme)).toBe('default-dark');
    await dark.context().close();
    const light = await newPage({ colorScheme: 'light' });
    await light.goto(URL);
    expect(await light.evaluate(() => document.documentElement.dataset.theme)).toBe('default-light');
    await light.context().close();
  }, 30000);

  it('T steps to the next theme, updates the URL and the nav links', async () => {
    const page = await newPage();
    await page.goto(URL);
    expect(await page.evaluate(() => document.documentElement.dataset.theme)).toBe('default-dark');
    await page.keyboard.press('T');
    const after = await page.evaluate(() => ({
      theme: document.documentElement.dataset.theme,
      search: location.search,
      hrefs: [...document.querySelectorAll('a[data-nav]')].map((a) => a.getAttribute('href')),
    }));
    expect(after.theme).toBe('default-light');
    expect(after.search).toContain('theme=default-light');
    for (const href of after.hrefs) expect(href).toContain('theme=default-light');
    await page.context().close();
  }, 30000);

  it('t opens the theme popover, ? opens the shortcut list, Esc closes both', async () => {
    const page = await newPage();
    await page.goto(URL);
    const open = (id: string) => page.evaluate((id) => document.getElementById(id)?.matches(':popover-open'), id);
    expect(await open('themes')).toBe(false);
    expect(await open('help')).toBe(false);
    await page.keyboard.press('t');
    expect(await open('themes')).toBe(true);
    await page.keyboard.press('Escape');
    expect(await open('themes')).toBe(false);
    await page.keyboard.press('?');
    expect(await open('help')).toBe(true);
    // The list documents every mapped key.
    const dts = await page.evaluate(() => [...document.querySelectorAll('#help dt')].map((d) => d.textContent));
    expect(dts.join(' ')).not.toContain('1 2 3');
    for (const k of ['t', 'T', 'j k', '[ ]', 'a', '/', '?']) expect(dts.join(' ')).toContain(k);
    await page.keyboard.press('Escape');
    expect(await open('help')).toBe(false);
    await page.context().close();
  }, 30000);

  it('keys are ignored while typing in a real input or textarea', async () => {
    const page = await newPage();
    await page.goto(URL);
    await page.evaluate(() => {
      const main = document.getElementById('main')!;
      const i = document.createElement('input');
      i.id = 'probe-input';
      const t = document.createElement('textarea');
      t.id = 'probe-textarea';
      main.append(i, t);
    });
    for (const id of ['probe-input', 'probe-textarea']) {
      await page.focus('#' + id);
      await page.keyboard.press('1');
      await page.keyboard.press('t');
      await page.keyboard.press('?');
      const state = await page.evaluate(() => ({
        url: location.href,
        themes: document.getElementById('themes')?.matches(':popover-open'),
        help: document.getElementById('help')?.matches(':popover-open'),
        active: document.activeElement?.id,
      }));
      expect(state.url).toBe(URL);
      expect(state.themes).toBe(false);
      expect(state.help).toBe(false);
      expect(state.active).toBe(id);
      await page.keyboard.press('Escape');
      expect(await page.evaluate(() => document.activeElement?.id)).not.toBe(id);
    }
    await page.context().close();
  }, 30000);

  it('390px header is one row (wordmark, Reports, badge, theme); no overflow at 320', async () => {
    const page = await newPage({ viewport: { width: 390, height: 844 } });
    await page.goto(URL);
    const layout = await page.evaluate(() => {
      const r = (sel: string) => {
        const el = document.querySelector(sel)!;
        const b = el.getBoundingClientRect();
        return { top: Math.round(b.top), left: Math.round(b.left), h: Math.round(b.height), w: Math.round(b.width) };
      };
      return {
        brand: r('.brand'),
        tab: r('.tab'),
        badge: r('.await-link'),
        theme: r('.theme-btn'),
        tabs: [...document.querySelectorAll('.tabs a')].map((a) => {
          const b = a.getBoundingClientRect();
          return { top: Math.round(b.top), h: Math.round(b.height) };
        }),
        barWidth: Math.round(document.querySelector('.bar')!.getBoundingClientRect().width),
        overflow: document.documentElement.scrollWidth - window.innerWidth,
      };
    });
    // Row one: wordmark leads at the gutter, then Reports, badge, theme button.
    expect(layout.brand.left).toBeLessThanOrEqual(16);
    expect(layout.brand.left).toBeLessThan(layout.tab.left);
    expect(layout.tab.left).toBeLessThan(layout.badge.left);
    expect(layout.brand.top).toBe(layout.tab.top);
    expect(layout.brand.top).toBe(layout.badge.top);
    expect(layout.badge.top).toBe(layout.theme.top);
    // D3: no dead page tabs remain; the single real page link is inline.
    expect(layout.tabs).toHaveLength(0);
    expect(layout.overflow).toBeLessThanOrEqual(0);
    await page.setViewportSize({ width: 320, height: 844 });
    expect(await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)).toBeLessThanOrEqual(0);
    await page.context().close();
  }, 30000);

  it('renders readable without JavaScript and makes zero network requests', async () => {
    const page = await newPage({ javaScriptEnabled: false });
    await page.goto(URL);
    const visible = await page.evaluate(() => ({
      tabs: [...document.querySelectorAll('.tabs a')].map((a) => a.textContent),
      badge: document.querySelector('.await-link')?.textContent,
      bar: document.querySelector('.bar') !== null,
    }));
    expect(visible.tabs).toEqual([]);
    expect(visible.badge).toContain('4 awaiting you');
    expect(visible.bar).toBe(true);
    expect(page.net).toEqual([]);
    await page.context().close();
  }, 30000);
});