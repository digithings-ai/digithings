// L2 goal-reader goldens. Run from this worktree:
//   node_modules/.bin/vitest run digidev/dashboard/data/
// The nine lane files are short synthetic ledgers. Expected text is the
// contract cut: markdown and links stripped, then the first sentence, or
// 140 characters plus an ellipsis when that sentence is longer.
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { describe, expect, it } from 'vitest';
import { readGoal } from './goal-reader';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const FIXTURES = path.join(HERE, 'fixtures');

const LANES = [
  'dev',
  'digithings',
  'digiquant',
  'modules',
  'admin',
  'datatap',
  '12x',
  'digichat',
  'ops-release',
] as const;

const GOLDEN: Record<(typeof LANES)[number], { text: string; src: string; note: string | null }> = {
  dev: {
    text: 'Keep the local workspace checks green so a fresh checkout can run the suite without a broken tool, a missing file, or a step that only one m…',
    src: 'dev.md:4',
    note: null,
  },
  digithings: {
    text: 'Ship the public notes for the platform once the checklist is signed and the package versions match the tag the release owner named for this …',
    src: 'digithings.md:2',
    note: null,
  },
  digiquant: {
    text: 'Publish the stats kernel so the nightly job writes one row per symbol and the table stays small enough to scan before the open, with no seco…',
    src: 'digiquant.md:2',
    note: null,
  },
  modules: {
    text: 'Modules stay on one version line.',
    src: 'modules.md:2',
    note: null,
  },
  admin: {
    text: 'Admin keeps the roster and the access notes together so a new operator can see who holds each duty without opening a second book or guessing…',
    src: 'admin.md:2',
    note: null,
  },
  datatap: {
    text: 'Move the trial data through one checked path so a failed load stops in the open and the next run starts from the last good batch, not from a…',
    src: 'datatap.md:2',
    note: null,
  },
  '12x': {
    text: 'Hold the runner on the older record until the clock and the queue agree on one start time for the nightly pass and the spare worker stays id…',
    src: '12x.md:2',
    note: 'older record',
  },
  digichat: {
    text: 'Keep the session route answering under the trial cap so a long thread stays readable and the next reply does not wait on a cold start or a m…',
    src: 'digichat.md:2',
    note: null,
  },
  'ops-release': {
    text: 'The release candidate is checked before the tag.',
    src: 'ops-release.md:2',
    note: null,
  },
};

describe('goal reader', () => {
  it.each(LANES)('reads the %s golden', (lane) => {
    const file = `${lane}.md`;
    const markdown = fs.readFileSync(path.join(FIXTURES, file), 'utf8');
    const result = readGoal(markdown, lane, file);
    expect(result).toEqual({ lane, ...GOLDEN[lane] });
  });

  it('strips the digithings link and the digiquant code marks', () => {
    const linked = fs.readFileSync(path.join(FIXTURES, 'digithings.md'), 'utf8');
    const coded = fs.readFileSync(path.join(FIXTURES, 'digiquant.md'), 'utf8');
    expect(linked).toContain('https://example.invalid/platform');
    expect(coded).toContain('`stats`');
    const linkResult = readGoal(linked, 'digithings', 'digithings.md');
    const codeResult = readGoal(coded, 'digiquant', 'digiquant.md');
    expect(linkResult.text).not.toContain('http');
    expect(linkResult.text).toContain('platform');
    expect(codeResult.text).not.toContain('`');
    expect(codeResult.text).toContain('stats');
  });

  it('returns text null when the ledger has no goal heading', () => {
    const markdown = fs.readFileSync(path.join(FIXTURES, 'no-goal.md'), 'utf8');
    expect(markdown).not.toContain('## Goal / current epic');
    expect(readGoal(markdown, 'datatap', 'no-goal.md')).toEqual({ lane: 'datatap', text: null });
  });

  it('returns text null when the heading has no bullet or paragraph', () => {
    const markdown = '## Goal / current epic\n\n## Next\nNothing here.\n';
    expect(readGoal(markdown, 'admin', 'admin.md')).toEqual({ lane: 'admin', text: null });
  });
});

// L2 review probes (dashboard-l2-review-f726ce20.md). F1: the italic strip
// must not eat underscores inside identifiers, while real emphasis still
// strips. F2: a leading numbered list marker is not a sentence end.
describe('goal reader L2 review probes', () => {
  const probe = (body: string) => readGoal(`## Goal / current epic\n\n${body}\n`, 'dev', 'probe.md');
  const expected = (text: string) => ({ lane: 'dev', text, src: 'probe.md:3', note: null });

  it('F1: keeps underscores inside identifiers', () => {
    expect(probe('Fix my_var_name and other_thing now.')).toEqual(
      expected('Fix my_var_name and other_thing now.'),
    );
  });

  it('F1: keeps double underscores inside identifiers', () => {
    expect(probe('Fix my__var__name today.')).toEqual(expected('Fix my__var__name today.'));
  });

  it('F1: still strips single-underscore emphasis', () => {
    expect(probe('_keep_ the rest.')).toEqual(expected('keep the rest.'));
  });

  it('F1: still strips double-underscore emphasis', () => {
    expect(probe('__keep__ the rest.')).toEqual(expected('keep the rest.'));
  });

  it('F2: a numbered list marker with a period is not a sentence end', () => {
    expect(probe('1. Ship the notes once the checklist is signed.')).toEqual(
      expected('Ship the notes once the checklist is signed.'),
    );
  });

  it('F2: a numbered list marker with a parenthesis is not a sentence end', () => {
    expect(probe('2) Ship the notes once the checklist is signed.')).toEqual(
      expected('Ship the notes once the checklist is signed.'),
    );
  });
});
