// L2 milestone-reader tests. Run from this worktree:
//   node_modules/.bin/vitest run digidev/dashboard/data/
// The live GET is unauthenticated. A non-200 or a throw still passes by
// taking the provider-unavailable path. No token file is read.
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { describe, expect, it } from 'vitest';
import { readMilestones } from './milestone-reader';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const MILESTONES_URL =
  'http://127.0.0.1:3000/api/v1/repos/digithings-ai/digithings/milestones?state=all';
const TITLES = ['EOY-2026 RC1', 'EOY-2026 Release'] as const;

function listFiles(dir: string): string[] {
  const out: string[] = [];
  for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
    const full = path.join(dir, entry.name);
    if (entry.isDirectory()) out.push(...listFiles(full));
    else out.push(full);
  }
  return out.sort();
}

describe('milestone reader', () => {
  it('keeps the two named milestones and stamps readAt', async () => {
    const payload = JSON.parse(fs.readFileSync(path.join(HERE, 'fixtures', 'milestones.json'), 'utf8'));
    const now = new Date('2026-11-19T18:00:00.000Z');
    const result = await readMilestones(async () => new Response(JSON.stringify(payload), { status: 200 }), now);
    expect(result).toEqual({
      milestones: [
        {
          title: 'EOY-2026 RC1',
          due_on: '2026-12-18T00:00:00Z',
          open_issues: 4,
          closed_issues: 2,
          created_at: '2026-01-02T00:00:00Z',
        },
        {
          title: 'EOY-2026 Release',
          due_on: '2026-12-31T00:00:00Z',
          open_issues: 1,
          closed_issues: 0,
          created_at: '2026-01-15T00:00:00Z',
        },
      ],
      readAt: '2026-11-19T18:00:00.000Z',
    });
  });

  it('returns provider-unavailable and does not throw when the forge is down', async () => {
    await expect(
      readMilestones(async () => {
        throw new Error('connect ECONNREFUSED 127.0.0.1:3000');
      }),
    ).resolves.toEqual({ error: 'provider-unavailable' });

    await expect(
      readMilestones(async () => new Response('down', { status: 503 })),
    ).resolves.toEqual({ error: 'provider-unavailable' });

    await expect(
      readMilestones(async () => new Response('not-json', { status: 200 })),
    ).resolves.toEqual({ error: 'provider-unavailable' });
  });

  it('sends the milestone request with no Authorization header', async () => {
    const seen: Array<{ url: string; init: RequestInit | undefined }> = [];
    const fetchImpl: typeof fetch = async (input, init) => {
      seen.push({ url: String(input), init });
      return new Response('[]', { status: 200 });
    };
    await readMilestones(fetchImpl);
    expect(seen).toHaveLength(1);
    expect(seen[0].url).toBe(MILESTONES_URL);
    const headers = new Headers(seen[0].init?.headers);
    expect(headers.has('Authorization')).toBe(false);
    expect(headers.has('authorization')).toBe(false);
    const raw = JSON.stringify(seen[0].init ?? {});
    expect(raw.toLowerCase()).not.toContain('authorization');
    expect(raw.toLowerCase()).not.toContain('bearer');
  });

  it('does not write a cache file', async () => {
    const before = listFiles(HERE);
    await readMilestones(async () => new Response('[]', { status: 200 }));
    expect(listFiles(HERE)).toEqual(before);
  });

  it('matches a live unauthenticated read, or reports provider-unavailable', async () => {
    let body: unknown = null;
    let ok = false;
    try {
      const response = await fetch(MILESTONES_URL, { signal: AbortSignal.timeout(5000) });
      if (response.ok) {
        body = await response.json();
        ok = Array.isArray(body);
      }
    } catch {
      ok = false;
    }

    const result = await readMilestones();
    if (!ok) {
      expect(result).toEqual({ error: 'provider-unavailable' });
      return;
    }

    expect(result).not.toHaveProperty('error');
    if (!('milestones' in result)) throw new Error('expected milestones');
    const rows = body as Array<{ title: string; open_issues: number; closed_issues: number }>;
    for (const title of TITLES) {
      const fromApi = rows.find((row) => row.title === title);
      const fromReader = result.milestones.find((row) => row.title === title);
      expect(fromApi).toBeTruthy();
      expect(fromReader?.open_issues).toBe(fromApi?.open_issues);
      expect(fromReader?.closed_issues).toBe(fromApi?.closed_issues);
    }
    expect(result.readAt).toMatch(/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{3}Z$/);
  });
});
