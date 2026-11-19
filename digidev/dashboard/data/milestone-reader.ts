// Read-only Forgejo milestone snapshot. No credential, no cache file.
// A down forge, a non-200, or a throw becomes the SPEC error string.

export type MilestoneRow = {
  title: string;
  due_on: string | null;
  open_issues: number;
  closed_issues: number;
  created_at: string | null;
};

export type MilestoneRead =
  | { milestones: MilestoneRow[]; readAt: string }
  | { error: 'provider-unavailable' };

const MILESTONES_URL =
  'http://127.0.0.1:3000/api/v1/repos/digithings-ai/digithings/milestones?state=all';
const TITLES = ['EOY-2026 RC1', 'EOY-2026 Release'] as const;

type ForgeMilestone = {
  title?: unknown;
  due_on?: unknown;
  open_issues?: unknown;
  closed_issues?: unknown;
  created_at?: unknown;
};

export async function readMilestones(
  fetchImpl: typeof fetch = globalThis.fetch,
  now: Date = new Date(),
): Promise<MilestoneRead> {
  try {
    const response = await fetchImpl(MILESTONES_URL, { signal: AbortSignal.timeout(5000) });
    if (!response.ok) return { error: 'provider-unavailable' };
    const body: unknown = await response.json();
    if (!Array.isArray(body)) return { error: 'provider-unavailable' };
    return { milestones: pickMilestones(body as ForgeMilestone[]), readAt: now.toISOString() };
  } catch {
    return { error: 'provider-unavailable' };
  }
}

function pickMilestones(rows: ForgeMilestone[]): MilestoneRow[] {
  const milestones: MilestoneRow[] = [];
  for (const title of TITLES) {
    const row = rows.find((item) => item && item.title === title);
    if (!row || typeof row.open_issues !== 'number' || typeof row.closed_issues !== 'number') continue;
    milestones.push({
      title,
      due_on: typeof row.due_on === 'string' ? row.due_on : null,
      open_issues: row.open_issues,
      closed_issues: row.closed_issues,
      created_at: typeof row.created_at === 'string' ? row.created_at : null,
    });
  }
  return milestones;
}
