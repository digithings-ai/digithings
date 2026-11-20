// Read-only goal line from a lane ledger. The page copy for a missing
// heading ("No goal source.") belongs to the lane page, not this reader.

export type GoalRead =
  | { lane: string; text: null }
  | { lane: string; text: string; src: string; note: string | null };

const STANDARD_HEADING = '## Goal / current epic';
const OLDER_HEADING = '## Goal / current epic (older record)';
const LIMIT = 140;

export function readGoal(markdown: string, lane: string, fileLabel: string): GoalRead {
  const lines = markdown.split(/\r?\n/);
  let heading = -1;
  let older = false;
  for (let index = 0; index < lines.length; index += 1) {
    const trimmed = lines[index].trim();
    if (trimmed === STANDARD_HEADING) {
      heading = index;
      older = false;
      break;
    }
    if (trimmed === OLDER_HEADING) {
      heading = index;
      older = true;
      break;
    }
  }
  if (heading < 0) return { lane, text: null };

  let cursor = heading + 1;
  while (cursor < lines.length && lines[cursor].trim() === '') cursor += 1;
  if (cursor >= lines.length || isHeading(lines[cursor])) return { lane, text: null };

  const srcLine = cursor + 1;
  const raw = isBullet(lines[cursor]) ? firstBullet(lines, cursor) : firstParagraph(lines, cursor);
  const stripped = stripMarkdown(raw);
  if (!stripped) return { lane, text: null };

  return {
    lane,
    text: cutGoal(stripped),
    src: `${fileLabel}:${srcLine}`,
    note: older ? 'older record' : null,
  };
}

function isHeading(line: string): boolean {
  return /^#{1,6} /.test(line);
}

function isBullet(line: string): boolean {
  return /^\s*(?:[-*+]|\d+[.)])\s+/.test(line);
}

function firstBullet(lines: string[], start: number): string {
  const parts = [lines[start].replace(/^\s*(?:[-*+]|\d+[.)])\s+/, '')];
  for (let index = start + 1; index < lines.length; index += 1) {
    const line = lines[index];
    if (line.trim() === '' || isBullet(line) || isHeading(line)) break;
    parts.push(line.trim());
  }
  return parts.join(' ');
}

function firstParagraph(lines: string[], start: number): string {
  const parts: string[] = [];
  for (let index = start; index < lines.length; index += 1) {
    const line = lines[index];
    if (line.trim() === '' || isHeading(line) || (index > start && isBullet(line))) break;
    parts.push(line.trim());
  }
  return parts.join(' ');
}

function stripMarkdown(input: string): string {
  let text = input.replace(/!\[([^\]]*)\]\([^)]*\)/g, '$1');
  let previous = '';
  while (previous !== text) {
    previous = text;
    text = text.replace(/\[([^\]]*)\]\([^)]*\)/g, '$1');
  }
  text = text.replace(/<https?:\/\/[^>\s]+>/g, '');
  text = text.replace(/https?:\/\/\S+/g, '');
  text = text.replace(/`([^`]*)`/g, '$1');
  text = text.replace(/\*\*([^*]+)\*\*/g, '$1');
  // Emphasis needs a non-word boundary on both sides so underscores inside
  // identifiers (my_var_name, my__var__name) survive the display-only strip.
  text = text.replace(/(^|[^\w])__([^_]+)__(?=[^\w]|$)/g, '$1$2');
  text = text.replace(/\*([^*]+)\*/g, '$1');
  text = text.replace(/(^|[^\w])_([^_]+)_(?=[^\w]|$)/g, '$1$2');
  return text.replace(/\s+/g, ' ').trim();
}

function cutGoal(text: string): string {
  const end = firstSentenceEnd(text);
  if (end !== -1 && end + 1 <= LIMIT) return text.slice(0, end + 1);
  if (text.length <= LIMIT) return text;
  return `${text.slice(0, LIMIT)}…`;
}

function firstSentenceEnd(text: string): number {
  for (let index = 0; index < text.length; index += 1) {
    const char = text[index];
    if (char !== '.' && char !== '!' && char !== '?') continue;
    const next = text[index + 1];
    if (next === undefined || /\s/.test(next)) return index;
  }
  return -1;
}
