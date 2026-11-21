// digidev dashboard — L5 milestone strip.
// Renders a snapshot argument. It does not request anything and it does not
// read storage. The source line is always present.

import { buildMeterMarkup, daysLeft } from './meter.ts';

export const FIXTURE_CLOCK = '2026-11-19T06:00:00+01:00';

/**
 * Created at local midnight five days and six hours before the fixture clock.
 * RC1's due date 2026-12-18 ends at the next local midnight
 * (2026-12-19T00:00:00+01:00): 126h elapsed / 840h span = 0.15.
 */
export const RC1_CREATED_AT = '2026-11-14T00:00:00+01:00';

export const SOURCE_LINE = 'Source: local Forgejo. Not live.';

export type MilestoneSnapshot = {
  title: string;
  open: number;
  closed: number;
  dueOn: string;
  createdAt: string;
};

export const FIXTURE_SNAPSHOT: readonly MilestoneSnapshot[] = [
  {
    title: 'EOY-2026 RC1',
    open: 64,
    closed: 41,
    dueOn: '2026-12-18',
    createdAt: RC1_CREATED_AT,
  },
  {
    title: 'EOY-2026 Release',
    open: 0,
    closed: 0,
    dueOn: '2026-12-31',
    createdAt: RC1_CREATED_AT,
  },
];

const WEEKDAYS = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'];
const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];

export function formatDue(dueOn: string): string {
  const [y, m, d] = dueOn.slice(0, 10).split('-').map(Number);
  const weekday = WEEKDAYS[new Date(Date.UTC(y, m - 1, d)).getUTCDay()];
  return `due ${weekday} ${d} ${MONTHS[m - 1]} ${y}`;
}

function esc(s: string): string {
  return s
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;');
}

export function buildMilestoneStrip(args: {
  milestones: readonly MilestoneSnapshot[];
  now: string;
  sourceLine?: string;
}): string {
  const source = args.sourceLine ?? SOURCE_LINE;
  const articles = args.milestones
    .map((ms) => {
      const meter = buildMeterMarkup({
        title: ms.title,
        open: ms.open,
        closed: ms.closed,
        createdAt: ms.createdAt,
        dueOn: ms.dueOn,
        now: args.now,
      });
      return (
        `<article class="mile" data-milestone="${esc(ms.title)}">` +
        `<p class="big num"><span class="count">${daysLeft(ms.dueOn, args.now)}</span><small>days left</small></p>` +
        `<div class="hd"><h2>${esc(ms.title)}</h2><span class="due">${esc(formatDue(ms.dueOn))}</span></div>` +
        meter +
        `</article>`
      );
    })
    .join('');
  return (
    `<section class="ms-strip" aria-label="Milestones">` +
    articles +
    `<p class="src">${esc(source)}</p>` +
    `</section>`
  );
}
