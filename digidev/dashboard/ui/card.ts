// digidev dashboard — L3 card markup and status-dot meta.
// card.html is a single-file fixture (0 requests, design-spec 11): it inlines
// status-dot.css and the card chrome styles, and embeds the fixture cards
// built from buildCardMarkup. This module stays the canonical source for
// status words, shape classes, and the details markup contract.

export type DotKind = 'running' | 'idle' | 'awaiting' | 'review' | 'failed';

export type CardChrome =
  | 'default'
  | 'hover'
  | 'focus'
  | 'open'
  | 'awaiting'
  | 'stored';

export const DOT_KINDS: readonly DotKind[] = [
  'running',
  'idle',
  'awaiting',
  'review',
  'failed',
] as const;

export const CARD_CHROME_STATES: readonly CardChrome[] = [
  'default',
  'hover',
  'focus',
  'open',
  'awaiting',
  'stored',
] as const;

export const DOT_META: Record<
  DotKind,
  { shapeClass: 'run' | 'idle' | 'await' | 'rev' | 'fail'; word: string }
> = {
  running: { shapeClass: 'run', word: 'running' },
  idle: { shapeClass: 'idle', word: 'idle' },
  awaiting: { shapeClass: 'await', word: 'awaiting you' },
  review: { shapeClass: 'rev', word: 'in review' },
  failed: { shapeClass: 'fail', word: 'failed' },
};

export type CardTag = { kind: 'awaiting' | 'pr'; label: string };

export type CardModel = {
  id: string;
  title: string;
  ref: string;
  age: string;
  status: DotKind;
  tag?: CardTag;
  stored?: boolean;
  open?: boolean;
  chrome?: CardChrome;
  worker?: string;
  next?: string;
  owner?: string;
  updated?: string;
};

function esc(s: string): string {
  return s
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;');
}

/** Build a `<details class="card">` element. The id is never the heading. */
export function buildCardMarkup(model: CardModel): string {
  const meta = DOT_META[model.status];
  const classes = ['card'];
  if (model.stored) classes.push('stored');
  if (model.chrome === 'hover') classes.push('is-hover');
  if (model.chrome === 'focus') classes.push('is-focus');
  if (model.status === 'awaiting' || model.chrome === 'awaiting') classes.push('is-awaiting');

  const attrs: string[] = [`class="${classes.join(' ')}"`, `data-id="${esc(model.id)}"`];
  if (model.chrome) attrs.push(`data-chrome="${model.chrome}"`);
  if (model.stored) attrs.push('data-stored');
  if (model.status === 'awaiting' || model.tag?.kind === 'awaiting') attrs.push('data-await="1"');
  if (model.open || model.chrome === 'open') attrs.push('open');

  const tag = model.tag
    ? `<span class="chip ${model.tag.kind === 'awaiting' ? 'aw' : 'pr'}">${esc(model.tag.label)}</span>`
    : `<span class="chip-slot" aria-hidden="true"></span>`;

  const stateWord = model.stored
    ? `${meta.word} · stored card, no live thread read`
    : meta.word;

  const bodyNote = model.stored
    ? `<p class="stored-note">Stored card — no live thread read.</p>`
    : '';

  return (
    `<details ${attrs.join(' ')}>` +
    `<summary>` +
    `<i class="dot ${meta.shapeClass}" aria-hidden="true"></i>` +
    `<span class="st-word">${esc(meta.word)}</span>` +
    `<span class="t">${esc(model.title)}</span>` +
    `${tag}` +
    `<span class="sub">${esc(model.ref)} · ${esc(model.age)}</span>` +
    `</summary>` +
    `<div class="body">` +
    bodyNote +
    `<dl>` +
    `<dt>Worker</dt><dd>${esc(model.worker ?? '—')}</dd>` +
    `<dt>Next</dt><dd>${esc(model.next ?? '—')}</dd>` +
    `<dt>Owner</dt><dd>${esc(model.owner ?? '—')}</dd>` +
    `<dt>State</dt><dd>${esc(stateWord)}</dd>` +
    `<dt>Updated</dt><dd>${esc(model.updated ?? model.age)}</dd>` +
    `</dl>` +
    `</div>` +
    `</details>`
  );
}

/** Toggle a details card. Native Enter/Space on <summary> also work. */
export function toggleCard(details: HTMLDetailsElement): void {
  details.open = !details.open;
}
