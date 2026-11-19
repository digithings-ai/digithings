// digidev dashboard — L5 meter.
// Fill is the closed share. The tick is time used, clamped to 0..1.
// A date-only due covers that whole local day: the window ends at the next
// local midnight in the clock's offset. Due today (same calendar date as the
// clock) therefore still has time left until that midnight; days left is 0
// and the tick is the real ratio. A due date before today clamps the tick
// to the end. Zero issues (0 open and 0 closed) are a separate state:
// hatched track, tick still drawn, text "No issues assigned yet".

export type MeterInput = {
  title: string;
  open: number;
  closed: number;
  createdAt: string;
  dueOn: string;
  now: string;
};

/** Half up (towards +∞) for a non-negative percentage. */
export function roundHalfUp(value: number): number {
  return Math.floor(value + 0.5);
}

/** closed / (open + closed). Both zero → 0. */
export function closedShare(open: number, closed: number): number {
  const total = open + closed;
  if (total <= 0) return 0;
  return closed / total;
}

function ymd(isoOrDate: string): [number, number, number] {
  const m = isoOrDate.match(/^(\d{4})-(\d{2})-(\d{2})/);
  if (!m) throw new Error(`expected a calendar date: ${isoOrDate}`);
  return [Number(m[1]), Number(m[2]), Number(m[3])];
}

function utcDay(y: number, month: number, d: number): number {
  return Date.UTC(y, month - 1, d);
}

/** Calendar days from the clock's date to the due date. Due today is 0. */
export function daysLeft(dueOn: string, now: string): number {
  const due = ymd(dueOn);
  const today = ymd(now);
  return Math.round((utcDay(due[0], due[1], due[2]) - utcDay(today[0], today[1], today[2])) / 86400000);
}

function offsetSuffix(now: string): string {
  if (/[zZ]$/.test(now)) return 'Z';
  const m = now.match(/([+-]\d{2}:\d{2})$/);
  if (!m) throw new Error(`clock needs an offset: ${now}`);
  return m[1];
}

/** Exclusive end of a date-only due: next local midnight in the clock's offset. */
function windowEndMs(dueOn: string, now: string): number {
  const [y, month, d] = ymd(dueOn);
  const end = new Date(Date.UTC(y, month - 1, d + 1));
  const yyyy = end.getUTCFullYear();
  const mm = String(end.getUTCMonth() + 1).padStart(2, '0');
  const dd = String(end.getUTCDate()).padStart(2, '0');
  return Date.parse(`${yyyy}-${mm}-${dd}T00:00:00${offsetSuffix(now)}`);
}

/**
 * (now - created) / (window end - created), clamped to 0..1.
 * Past the window (due date before today, at this clock) returns 1.
 * Before created returns 0.
 */
export function timeUsed(createdAt: string, dueOn: string, now: string): number {
  const start = Date.parse(createdAt);
  const end = windowEndMs(dueOn, now);
  const at = Date.parse(now);
  const span = end - start;
  if (!(span > 0)) return at >= end ? 1 : 0;
  const ratio = (at - start) / span;
  if (ratio < 0) return 0;
  if (ratio > 1) return 1;
  return ratio;
}

/** Ratio × 100, six decimal places, trailing zeros dropped. */
export function formatCssPercent(ratio: number): string {
  const pct = Math.round(ratio * 100 * 1e6) / 1e6;
  return `${pct}%`;
}

export function meterNumbers(input: MeterInput): string {
  const total = input.open + input.closed;
  if (total === 0) return 'No issues assigned yet';
  const closedPct = roundHalfUp(closedShare(input.open, input.closed) * 100);
  const timePct = roundHalfUp(timeUsed(input.createdAt, input.dueOn, input.now) * 100);
  return `${input.closed} / ${total} closed (${closedPct}%) · ${input.open} open · ${timePct}% of time used`;
}

function esc(s: string): string {
  return s
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;');
}

/** Meter track plus the numbers line. The numbers are not inside the track. */
export function buildMeterMarkup(input: MeterInput): string {
  const total = input.open + input.closed;
  const zero = total === 0;
  const tick = timeUsed(input.createdAt, input.dueOn, input.now);
  const label = `${input.title}: ${input.closed} of ${total} issues closed`;
  const fill = zero
    ? ''
    : `<i style="width:${formatCssPercent(closedShare(input.open, input.closed))}"></i>`;
  return (
    `<div class="meter-block">` +
    `<div class="${zero ? 'meter empty' : 'meter'}" role="meter" aria-valuemin="0" aria-valuenow="${input.closed}" aria-valuemax="${total}" aria-label="${esc(label)}">` +
    fill +
    `<b style="left:${formatCssPercent(tick)}" aria-hidden="true"></b>` +
    `</div>` +
    `<p class="nums num">${esc(meterNumbers(input))}</p>` +
    `</div>`
  );
}
