// L5 meter + milestone strip — run from the worktree with:
//   /Users/chrisstefan/Code/digithings/node_modules/.bin/vitest run digidev/dashboard/ui/meter.test.ts
//
// Contract (leaves.md L5, design-spec §3 snapshot, §4.2, §7 Meter and Milestone strip):
//   - fill = closed / (open + closed); tick = time used, clamped to 0..1
//   - role="meter", aria-valuenow, aria-valuemax, aria-label naming issues closed
//   - numbers are text beside the bar (ink or mute on bg or surface)
//   - zero issues (0 open and 0 closed): hatched track, tick still drawn,
//     text exactly "No issues assigned yet", no percentage
//   - 0% (closed 0, open > 0) and 100% (open 0, closed > 0) are real edges
//   - a due date before today clamps the tick to the end
//   - due today is defined below (days left 0, tick is the real ratio)
//   - percentages round half up to an integer
//   - two articles, days left from calendar dates, stack under 760px
//   - source line always "Source: local Forgejo. Not live."
//   - renders a snapshot argument: no fetch, no Authorization, no token read
//   - text contrast ≥ 4.6:1 for the pairs this leaf paints, all 64 modes
//
// Fixture clock: 2026-11-19T06:00:00+01:00.
// A date-only due covers that whole local day. The window ends at the next
// local midnight, using the clock's offset. RC1 due 2026-12-18 therefore ends
// at 2026-12-19T00:00:00+01:00.
// RC1 created_at is 2026-11-14T00:00:00+01:00 (named RC1_CREATED_AT).
// Elapsed 126h / span 840h = 0.15, so the tick is 15% and the line reads
// "41 / 105 closed (39%) · 64 open · 15% of time used".
// Release uses the same created_at. Its window ends 2027-01-01T00:00:00+01:00
// (1152h), so the tick is 126/1152 = 10.9375%. The visible line has no percentage.
//
// Due today: the due calendar date equals the clock's calendar date.
// Days left is 0. The window is not over until the next local midnight, so
// the tick is NOT clamped (that clamp is only for a due date before today).
// Created at local midnight of the due day (2026-11-19T00:00:00+01:00), the
// 06:00 clock has used 6/24 of the day, so time used is exactly 0.25 (25%).
import { describe, it, expect, beforeAll, afterAll } from 'vitest';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';
import {
  buildMeterMarkup,
  closedShare,
  daysLeft,
  meterNumbers,
  roundHalfUp,
  timeUsed,
  type MeterInput,
} from './meter';
import {
  FIXTURE_CLOCK,
  FIXTURE_SNAPSHOT,
  RC1_CREATED_AT,
  SOURCE_LINE,
  buildMilestoneStrip,
} from './milestone-strip';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const DASH = path.dirname(HERE);
const METER_HTML = path.join(HERE, 'meter.html');
const METER_TS = path.join(HERE, 'meter.ts');
const STRIP_HTML = path.join(HERE, 'milestone-strip.html');
const STRIP_TS = path.join(HERE, 'milestone-strip.ts');
const TOKENS_CSS = path.join(DASH, 'theme', 'tokens.css');
const THEMES_JSON = path.join(DASH, 'theme', 'themes.generated.json');
const SHOTS = path.join(DASH, 'screenshots', 'l5');

const read = (p: string): string => (fs.existsSync(p) ? fs.readFileSync(p, 'utf8') : '');
const compact = (s: string): string => s.replace(/\s+/g, '');

const CLOCK = '2026-11-19T06:00:00+01:00';

const rc1: MeterInput = {
  title: 'EOY-2026 RC1',
  open: 64,
  closed: 41,
  createdAt: '2026-11-14T00:00:00+01:00',
  dueOn: '2026-12-18',
  now: CLOCK,
};
const release: MeterInput = {
  title: 'EOY-2026 Release',
  open: 0,
  closed: 0,
  createdAt: '2026-11-14T00:00:00+01:00',
  dueOn: '2026-12-31',
  now: CLOCK,
};
const zeroPct: MeterInput = {
  title: 'Zero percent',
  open: 4,
  closed: 0,
  createdAt: rc1.createdAt,
  dueOn: rc1.dueOn,
  now: CLOCK,
};
const full: MeterInput = {
  title: 'All closed',
  open: 0,
  closed: 4,
  createdAt: rc1.createdAt,
  dueOn: rc1.dueOn,
  now: CLOCK,
};
const halfUp: MeterInput = {
  title: 'Half up',
  open: 7,
  closed: 1,
  createdAt: rc1.createdAt,
  dueOn: rc1.dueOn,
  now: CLOCK,
};
// Due today — defined value, see the file header. Not the past-due clamp.
const dueToday: MeterInput = {
  title: 'Due today',
  open: 3,
  closed: 1,
  createdAt: '2026-11-19T00:00:00+01:00',
  dueOn: '2026-11-19',
  now: CLOCK,
};
const pastDue: MeterInput = {
  title: 'Past due',
  open: 2,
  closed: 2,
  createdAt: '2026-11-01T00:00:00+01:00',
  dueOn: '2026-11-18',
  now: CLOCK,
};
const notStarted: MeterInput = {
  title: 'Not started',
  open: 2,
  closed: 2,
  createdAt: '2026-12-01T00:00:00+01:00',
  dueOn: '2026-12-18',
  now: CLOCK,
};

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

describe('meter arithmetic', () => {
  it('names the fixture clock and the created_at that lands the tick at 15%', () => {
    expect(FIXTURE_CLOCK).toBe(CLOCK);
    expect(RC1_CREATED_AT).toBe('2026-11-14T00:00:00+01:00');
    expect(FIXTURE_SNAPSHOT[0]).toMatchObject({
      title: 'EOY-2026 RC1',
      open: 64,
      closed: 41,
      dueOn: '2026-12-18',
      createdAt: RC1_CREATED_AT,
    });
    expect(FIXTURE_SNAPSHOT[1]).toMatchObject({
      title: 'EOY-2026 Release',
      open: 0,
      closed: 0,
      dueOn: '2026-12-31',
      createdAt: RC1_CREATED_AT,
    });
    expect(SOURCE_LINE).toBe('Source: local Forgejo. Not live.');
  });

  it('rounds percentages half up to an integer', () => {
    expect(roundHalfUp(0)).toBe(0);
    expect(roundHalfUp(0.5)).toBe(1);
    expect(roundHalfUp(10.5)).toBe(11);
    expect(roundHalfUp(12.5)).toBe(13);
    expect(roundHalfUp((41 / 105) * 100)).toBe(39);
    expect(roundHalfUp(10.9375)).toBe(11);
    expect(roundHalfUp(100)).toBe(100);
  });

  it('computes closed share, including the 0/0, 0% and 100% edges', () => {
    expect(closedShare(64, 41)).toBeCloseTo(41 / 105, 12);
    expect(closedShare(0, 0)).toBe(0);
    expect(closedShare(4, 0)).toBe(0);
    expect(closedShare(0, 4)).toBe(1);
  });

  it('counts calendar days left at the fixture clock (29, 42, and due today = 0)', () => {
    expect(daysLeft('2026-12-18', CLOCK)).toBe(29);
    expect(daysLeft('2026-12-31', CLOCK)).toBe(42);
    expect(daysLeft('2026-11-19', CLOCK)).toBe(0);
    // A due date before today is negative. The strip numeral is not this case;
    // the tick clamp is asserted separately.
    expect(daysLeft('2026-11-18', CLOCK)).toBe(-1);
  });

  it('places the RC1 tick at 15% and the release tick at 10.9375%', () => {
    expect(timeUsed(RC1_CREATED_AT, '2026-12-18', CLOCK)).toBe(0.15);
    expect(timeUsed(RC1_CREATED_AT, '2026-12-31', CLOCK)).toBe(0.109375);
  });

  it('defines due today as days left 0 and time used 0.25, and clamps a past due tick to the end', () => {
    // Created at local midnight on the due day, clock 06:00 → 6/24 = 0.25.
    // The tick stays at the end only once the due date is before today.
    expect(timeUsed(dueToday.createdAt, dueToday.dueOn, CLOCK)).toBe(0.25);
    expect(daysLeft(dueToday.dueOn, CLOCK)).toBe(0);
    expect(timeUsed(pastDue.createdAt, pastDue.dueOn, CLOCK)).toBe(1);
    expect(timeUsed(notStarted.createdAt, notStarted.dueOn, CLOCK)).toBe(0);
  });
});

describe('meter text and markup', () => {
  it('renders the RC1 numbers line and a meter labelled as issues closed', () => {
    expect(meterNumbers(rc1)).toBe('41 / 105 closed (39%) · 64 open · 15% of time used');
    const html = buildMeterMarkup(rc1);
    expect(html).toContain('role="meter"');
    expect(html).toContain('aria-valuenow="41"');
    expect(html).toContain('aria-valuemax="105"');
    expect(html).toContain('aria-label="EOY-2026 RC1: 41 of 105 issues closed"');
    expect(html).toContain('width:39.047619%');
    expect(html).toContain('left:15%');
    expect(html).toContain('41 / 105 closed (39%) · 64 open · 15% of time used');
    expect(html).not.toMatch(/class="meter[^"]*empty/);
  });

  it('keeps 0% and 100% as real edges, not the zero-issue state', () => {
    expect(meterNumbers(zeroPct)).toBe('0 / 4 closed (0%) · 4 open · 15% of time used');
    expect(meterNumbers(full)).toBe('4 / 4 closed (100%) · 0 open · 15% of time used');
    expect(meterNumbers(halfUp)).toBe('1 / 8 closed (13%) · 7 open · 15% of time used');
    const emptyish = buildMeterMarkup(zeroPct);
    const done = buildMeterMarkup(full);
    expect(emptyish).not.toContain('No issues assigned yet');
    expect(emptyish).not.toMatch(/class="meter[^"]*empty/);
    expect(emptyish).toContain('width:0%');
    expect(emptyish).toContain('aria-valuenow="0"');
    expect(emptyish).toContain('aria-valuemax="4"');
    expect(done).not.toContain('No issues assigned yet');
    expect(done).not.toMatch(/class="meter[^"]*empty/);
    expect(done).toContain('width:100%');
    expect(done).toContain('aria-valuenow="4"');
    expect(done).toContain('aria-valuemax="4"');
    expect(done).toContain('issues closed');
  });

  it('hatches zero issues, keeps the tick, and says exactly "No issues assigned yet"', () => {
    expect(meterNumbers(release)).toBe('No issues assigned yet');
    expect(meterNumbers(release)).not.toMatch(/%/);
    const html = buildMeterMarkup(release);
    expect(html).toContain('No issues assigned yet');
    expect(html).toMatch(/class="meter empty"/);
    expect(html).toContain('role="meter"');
    expect(html).toContain('aria-valuenow="0"');
    expect(html).toContain('aria-valuemax="0"');
    expect(html).toContain('aria-label="EOY-2026 Release: 0 of 0 issues closed"');
    expect(html).toContain('left:10.9375%');
    expect(html).toMatch(/<b\b/);
    expect(html).not.toMatch(/<i\b/);
    const nums = html.slice(html.indexOf('class="nums'));
    expect(nums).not.toMatch(/%/);
  });

  it('draws due-today at 25% and a past-due tick at the end', () => {
    expect(meterNumbers(dueToday)).toBe('1 / 4 closed (25%) · 3 open · 25% of time used');
    expect(buildMeterMarkup(dueToday)).toContain('left:25%');
    expect(meterNumbers(pastDue)).toBe('2 / 4 closed (50%) · 2 open · 100% of time used');
    expect(buildMeterMarkup(pastDue)).toContain('left:100%');
    expect(buildMeterMarkup(notStarted)).toContain('left:0%');
  });

  it('puts the numbers outside the meter element', () => {
    const html = buildMeterMarkup(rc1);
    const meterStart = html.indexOf('role="meter"');
    const meterEnd = html.indexOf('</div>', meterStart);
    const numsAt = html.indexOf('41 / 105');
    expect(meterStart).toBeGreaterThanOrEqual(0);
    expect(numsAt).toBeGreaterThan(meterEnd);
  });
});

describe('milestone strip snapshot', () => {
  it('renders two articles, the days left, both meters, and the source line', () => {
    const html = buildMilestoneStrip({
      milestones: FIXTURE_SNAPSHOT,
      now: FIXTURE_CLOCK,
    });
    expect(html.match(/<article\b/g)?.length).toBe(2);
    expect(html).toContain('>29<');
    expect(html).toContain('>42<');
    expect(html).toContain('days left');
    expect(html).toContain('EOY-2026 RC1');
    expect(html).toContain('EOY-2026 Release');
    expect(html).toContain('due Fri 18 Dec 2026');
    expect(html).toContain('due Thu 31 Dec 2026');
    expect(html).toContain('41 / 105 closed (39%) · 64 open · 15% of time used');
    expect(html).toContain('No issues assigned yet');
    expect(html).toContain(SOURCE_LINE);
    expect(html).toContain('class="meter empty"');
    expect(html).not.toMatch(/fetch\s*\(|Authorization/);
  });

  it('keeps the source line when the only milestone has no issues', () => {
    const html = buildMilestoneStrip({
      milestones: [FIXTURE_SNAPSHOT[1]],
      now: FIXTURE_CLOCK,
    });
    expect(html).toContain(SOURCE_LINE);
    expect(html).toContain('No issues assigned yet');
    expect(html.match(/<article\b/g)?.length).toBe(1);
  });
});

describe('no fetch, no storage, painted pairs', () => {
  const owned = [METER_HTML, METER_TS, STRIP_HTML, STRIP_TS];

  it('owned sources never fetch, send Authorization, or touch storage', () => {
    for (const p of owned) {
      const src = read(p);
      expect(src, `${path.basename(p)} missing`).not.toBe('');
      expect(src, path.basename(p)).not.toMatch(/\bfetch\s*\(/);
      expect(src, path.basename(p)).not.toMatch(/XMLHttpRequest|WebSocket/);
      expect(src, path.basename(p)).not.toMatch(/Authorization/);
      expect(src, path.basename(p)).not.toMatch(/localStorage|sessionStorage|indexedDB/);
      expect(src, path.basename(p)).not.toMatch(/process\.env/);
      expect(src, path.basename(p)).not.toMatch(/Bearer\s|api[_-]?key|\.token/i);
    }
  });

  it('pages make no network references and inline the 15 L0 tokens', () => {
    const tokens = read(TOKENS_CSS);
    expect(tokens, 'tokens.css missing').not.toBe('');
    const pairs = (src: string) => {
      const out: Record<string, string> = {};
      for (const m of src.matchAll(/--([\w-]+):\s*(#[0-9a-fA-F]{6})/g)) out[m[1]] = m[2].toLowerCase();
      return out;
    };
    for (const p of [METER_HTML, STRIP_HTML]) {
      const html = read(p);
      expect(html).not.toMatch(/https?:\/\//);
      expect(html).not.toMatch(/<link[^>]+href|<img|src\s*=\s*["']http|@import|url\(\s*["']?http/i);
      const rootBlock = html.match(/:root\s*{[^}]*}/)?.[0] ?? '';
      expect(pairs(rootBlock), path.basename(p)).toEqual(pairs(tokens));
    }
  });

  it('meter chrome is 8px, track surface-2, fill accent, tick ink, hatch on empty', () => {
    for (const p of [METER_HTML, STRIP_HTML]) {
      const css = read(p);
      expect(css, path.basename(p)).toMatch(/\.meter\s*\{[^}]*height:\s*8px/);
      expect(css, path.basename(p)).toMatch(/\.meter\s*\{[^}]*background:\s*var\(--surface-2\)/);
      expect(css, path.basename(p)).toMatch(/\.meter\s*>\s*i\s*\{[^}]*background:\s*var\(--accent\)/);
      expect(css, path.basename(p)).toMatch(/\.meter\s*>\s*b\s*\{[^}]*background:\s*var\(--ink\)/);
      expect(css, path.basename(p)).toMatch(/\.meter\.empty\s*\{[^}]*repeating-linear-gradient/);
    }
  });

  it('text colours are only ink and mute, and the strip stacks under 760px', () => {
    for (const p of [METER_HTML, STRIP_HTML]) {
      const css = read(p);
      const used = [...css.matchAll(/(?<![\w-])color:\s*var\(--([a-z0-9-]+)\)/g)].map((m) => m[1]);
      expect(new Set(used), path.basename(p)).toEqual(new Set(['ink', 'mute']));
    }
    const strip = read(STRIP_HTML);
    expect(strip).toMatch(/\.ms-strip\s*\{[^}]*background:\s*var\(--surface\)/);
    expect(strip).toMatch(/@media\s*\(\s*max-width:\s*760px\s*\)/);
    expect(strip).toMatch(/\.nums\s*\{[^}]*color:\s*var\(--ink\)/);
    expect(strip).toMatch(/\.src\s*\{[^}]*color:\s*var\(--mute\)/);
    expect(strip).toMatch(/\.due\s*\{[^}]*color:\s*var\(--mute\)/);
  });
});

describe('text contrast 4.6:1 across all 64 modes', () => {
  it('ink and mute on bg and on surface meet 4.6:1 in every mode', () => {
    // Pairs this leaf paints (nothing is painted on --surface-2):
    //   page title: ink on bg
    //   page note: mute on bg
    //   days-left numeral, milestone title, numbers line: ink on surface
    //   "days left", due date, source line: mute on surface
    // The track is --surface-2 with no text. Fill is --accent. Tick is --ink.
    const gen = JSON.parse(read(THEMES_JSON) || '{}');
    expect(gen.themes, 'themes.generated.json missing').toBeTruthy();
    expect(gen.themes).toHaveLength(64);
    const fails: string[] = [];
    for (const th of gen.themes) {
      const pairs: ReadonlyArray<readonly [string, string, string, string]> = [
        ['ink', th.ink, 'bg', th.bg],
        ['mute', th.mute, 'bg', th.bg],
        ['ink', th.ink, 'surface', th.surface],
        ['mute', th.mute, 'surface', th.surface],
      ];
      for (const [fgName, fg, bgName, bg] of pairs) {
        const ratio = contrast(fg, bg);
        if (ratio < 4.6) fails.push(`${th.id}: ${fgName} on ${bgName} = ${ratio.toFixed(2)}`);
      }
    }
    expect(fails, fails.join('\n')).toEqual([]);
  });
});

describe('Playwright — layout, edges, screenshots', () => {
  const CACHE = path.join(os.homedir(), 'Library/Caches/ms-playwright');
  const discoverExec = (): string => {
    const found = fs
      .readdirSync(CACHE)
      .filter((d) => d.startsWith('chromium_headless_shell-'))
      .map((d) => path.join(CACHE, d, 'chrome-headless-shell-mac-arm64', 'chrome-headless-shell'))
      .filter((p) => fs.existsSync(p))
      .sort();
    return found.length
      ? found[found.length - 1]
      : path.join(CACHE, 'chromium_headless_shell-1254/chrome-headless-shell-mac-arm64/chrome-headless-shell');
  };
  const EXEC = discoverExec();
  const METER_URL = pathToFileURL(METER_HTML).href;
  const STRIP_URL = pathToFileURL(STRIP_HTML).href;
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  let browser: any;
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  const newPage = async (opts: Record<string, unknown> = {}): Promise<any> => {
    const ctx = await browser.newContext({
      viewport: { width: 1440, height: 900 },
      deviceScaleFactor: 1,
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
    expect(read(METER_HTML), 'meter.html must exist').not.toBe('');
    expect(read(STRIP_HTML), 'milestone-strip.html must exist').not.toBe('');
    const { chromium } = await import('playwright');
    browser = await chromium.launch({ executablePath: EXEC, headless: true });
  }, 60000);
  afterAll(async () => {
    await browser?.close();
  });

  it('meter.html shows the edges: hatch, 0%, 100%, due today, past-due tick', async () => {
    const page = await newPage();
    await page.goto(METER_URL);
    const report = await page.evaluate(() => {
      const one = (name: string) => {
        const root = document.querySelector(`[data-case="${name}"]`) as HTMLElement | null;
        if (!root) return { name, missing: true };
        const meter = root.querySelector('[role="meter"]') as HTMLElement | null;
        const nums = root.querySelector('.nums') as HTMLElement | null;
        const tick = meter?.querySelector('b') as HTMLElement | null;
        const fill = meter?.querySelector('i') as HTMLElement | null;
        const cs = meter ? getComputedStyle(meter) : null;
        return {
          name,
          missing: false,
          height: meter ? meter.getBoundingClientRect().height : 0,
          empty: meter?.classList.contains('empty') ?? false,
          label: meter?.getAttribute('aria-label') ?? '',
          now: meter?.getAttribute('aria-valuenow') ?? '',
          max: meter?.getAttribute('aria-valuemax') ?? '',
          nums: (nums?.textContent ?? '').trim(),
          numsInside: !!(nums && meter?.contains(nums)),
          hasTick: !!tick,
          hasFill: !!fill,
          // CSSOM rounds inline percentages (39.047619% comes back as 39.0476%).
          // The authored attribute is the contract.
          tickLeft: tick?.getAttribute('style') ?? '',
          fillWidth: fill?.getAttribute('style') ?? '',
          bgImage: cs?.backgroundImage ?? '',
          track: cs?.backgroundColor ?? '',
        };
      };
      const names = ['rc1', 'zero-pct', 'full', 'zero', 'past-due', 'due-today'];
      const rows = names.map(one);
      const surface2 = (document.querySelector('[data-case="rc1"] [role="meter"]') as HTMLElement | null)
        ? getComputedStyle(document.querySelector('[data-case="rc1"] [role="meter"]') as HTMLElement).backgroundColor
        : '';
      const textOnTrack: string[] = [];
      for (const el of document.querySelectorAll('body *')) {
        const node = el as HTMLElement;
        const hasText = [...node.childNodes].some(
          (n) => n.nodeType === Node.TEXT_NODE && (n.textContent ?? '').trim().length > 0,
        );
        if (!hasText) continue;
        let painted = '';
        let cur: HTMLElement | null = node;
        while (cur) {
          const bg = getComputedStyle(cur).backgroundColor;
          if (bg && bg !== 'rgba(0, 0, 0, 0)' && bg !== 'transparent') {
            painted = bg;
            break;
          }
          cur = cur.parentElement;
        }
        if (painted && painted === surface2) textOnTrack.push((node.textContent ?? '').trim().slice(0, 40));
      }
      return { rows, textOnTrack };
    });

    for (const row of report.rows) {
      expect(row.missing, row.name).toBe(false);
      expect(Math.round(row.height), row.name).toBe(8);
      expect(row.label, row.name).toMatch(/issues closed/);
      expect(row.numsInside, row.name).toBe(false);
      expect(row.hasTick, row.name).toBe(true);
    }
    const by = Object.fromEntries(report.rows.map((r) => [r.name, r]));
    expect(by.rc1.nums).toBe('41 / 105 closed (39%) · 64 open · 15% of time used');
    expect(by.rc1.now).toBe('41');
    expect(by.rc1.max).toBe('105');
    expect(by.rc1.fillWidth).toBe('width:39.047619%');
    expect(by.rc1.tickLeft).toBe('left:15%');
    expect(by.rc1.empty).toBe(false);
    expect(by['zero-pct'].nums).toBe('0 / 4 closed (0%) · 4 open · 15% of time used');
    expect(by['zero-pct'].empty).toBe(false);
    expect(by['zero-pct'].fillWidth).toBe('width:0%');
    expect(by.full.nums).toBe('4 / 4 closed (100%) · 0 open · 15% of time used');
    expect(by.full.fillWidth).toBe('width:100%');
    expect(by.full.empty).toBe(false);
    expect(by.zero.nums).toBe('No issues assigned yet');
    expect(by.zero.nums).not.toMatch(/%/);
    expect(by.zero.empty).toBe(true);
    expect(by.zero.hasFill).toBe(false);
    expect(by.zero.bgImage).toContain('repeating-linear-gradient');
    expect(by.zero.tickLeft).toBe('left:10.9375%');
    expect(by['due-today'].nums).toBe('1 / 4 closed (25%) · 3 open · 25% of time used');
    expect(by['due-today'].tickLeft).toBe('left:25%');
    expect(by['past-due'].tickLeft).toBe('left:100%');
    expect(report.textOnTrack, 'text painted on --surface-2').toEqual([]);
    expect(page.net).toEqual([]);
    await page.context().close();
  }, 30000);

  it('the strip is side by side at 1024px and stacked at 390px, source always visible', async () => {
    const wide = await newPage({ viewport: { width: 1024, height: 900 } });
    await wide.goto(`${STRIP_URL}?theme=default-dark`);
    const wideBox = await wide.evaluate(() => {
      const articles = [...document.querySelectorAll('article.mile')] as HTMLElement[];
      const src = document.querySelector('.ms-strip > .src');
      const box = (el: HTMLElement) => {
        const r = el.getBoundingClientRect();
        return { x: r.x, y: r.y, w: r.width, h: r.height, text: (el.textContent ?? '').replace(/\s+/g, ' ').trim() };
      };
      return {
        n: articles.length,
        a: articles.map(box),
        src: src ? (src.textContent ?? '').trim() : '',
        overflow: document.documentElement.scrollWidth - document.documentElement.clientWidth,
        theme: document.documentElement.dataset.theme ?? '',
      };
    });
    expect(wideBox.n).toBe(2);
    expect(wideBox.src).toBe('Source: local Forgejo. Not live.');
    expect(wideBox.theme).toBe('default-dark');
    expect(wideBox.a[0].text).toContain('29');
    expect(wideBox.a[0].text).toContain('41 / 105 closed (39%) · 64 open · 15% of time used');
    expect(wideBox.a[1].text).toContain('42');
    expect(wideBox.a[1].text).toContain('No issues assigned yet');
    expect(wideBox.a[1].x).toBeGreaterThan(wideBox.a[0].x + wideBox.a[0].w - 2);
    expect(Math.abs(wideBox.a[0].y - wideBox.a[1].y)).toBeLessThan(2);
    expect(wideBox.overflow).toBeLessThanOrEqual(1);
    expect(wide.net).toEqual([]);
    await wide.context().close();

    const narrow = await newPage({ viewport: { width: 390, height: 900 }, colorScheme: 'dark' });
    await narrow.goto(`${STRIP_URL}?theme=default-dark`);
    const narrowBox = await narrow.evaluate(() => {
      const articles = [...document.querySelectorAll('article.mile')] as HTMLElement[];
      const box = (el: HTMLElement) => {
        const r = el.getBoundingClientRect();
        return { x: r.x, y: r.y, bottom: r.bottom, w: r.width, text: (el.textContent ?? '').replace(/\s+/g, ' ').trim() };
      };
      const src = document.querySelector('.ms-strip > .src') as HTMLElement | null;
      return {
        a: articles.map(box),
        src: src ? (src.textContent ?? '').trim() : '',
        srcY: src ? src.getBoundingClientRect().y : 0,
        overflow: document.documentElement.scrollWidth - document.documentElement.clientWidth,
      };
    });
    expect(narrowBox.a).toHaveLength(2);
    expect(narrowBox.a[1].y).toBeGreaterThan(narrowBox.a[0].bottom - 1);
    expect(Math.abs(narrowBox.a[0].x - narrowBox.a[1].x)).toBeLessThan(2);
    expect(narrowBox.a[1].text).toContain('No issues assigned yet');
    expect(narrowBox.src).toBe('Source: local Forgejo. Not live.');
    expect(narrowBox.srcY).toBeGreaterThan(narrowBox.a[1].y);
    expect(narrowBox.overflow).toBeLessThanOrEqual(1);
    expect(narrow.net).toEqual([]);
    await narrow.context().close();
  }, 30000);

  it('writes strip screenshots: default dark, default light, 390px, zero-issue article', async () => {
    fs.mkdirSync(SHOTS, { recursive: true });
    const shoot = async (
      file: string,
      viewport: { width: number; height: number },
      theme: 'default-dark' | 'default-light',
      target: string,
    ) => {
      const page = await newPage({
        viewport,
        colorScheme: theme.endsWith('light') ? 'light' : 'dark',
      });
      await page.goto(`${STRIP_URL}?theme=${theme}`);
      const themeId = await page.evaluate(() => document.documentElement.dataset.theme);
      expect(themeId).toBe(theme);
      const visible = await page.evaluate(() => {
        const zero = document.querySelector('article.mile .meter.empty');
        const box = zero?.getBoundingClientRect();
        const src = document.querySelector('.ms-strip > .src');
        return {
          zero: !!box && box.width > 8 && box.height > 0,
          src: (src?.textContent ?? '').trim(),
        };
      });
      expect(visible.zero, `${file} zero-issue article`).toBe(true);
      expect(visible.src).toBe(SOURCE_LINE);
      await page.locator(target).screenshot({ path: path.join(SHOTS, file), animations: 'disabled' });
      const buf = fs.readFileSync(path.join(SHOTS, file));
      expect(buf.subarray(0, 8).toString('hex')).toBe('89504e470d0a1a0a');
      expect(buf.length).toBeGreaterThan(500);
      expect(page.net).toEqual([]);
      await page.context().close();
    };

    await shoot('l5-default-dark.png', { width: 1440, height: 900 }, 'default-dark', '.ms-strip');
    await shoot('l5-default-light.png', { width: 1440, height: 900 }, 'default-light', '.ms-strip');
    await shoot('l5-390.png', { width: 390, height: 900 }, 'default-dark', '.ms-strip');
    await shoot('l5-zero-issue.png', { width: 1440, height: 900 }, 'default-dark', 'article.mile:has(.meter.empty)');
  }, 30000);
});
