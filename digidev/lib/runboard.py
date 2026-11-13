"""Versioned setup state and read-only HTML/text projections.

No function writes files, dispatches work or grants approval. Evidence is a
receipt supplied by the orchestrator, not proof this module independently ran it.
"""
import copy
from datetime import datetime, timezone
from html import escape
import re

STATUSES = ('proposed', 'running', 'awaiting_input', 'blocked', 'applied',
            'verified', 'deferred', 'stale', 'cancelled')
FIELDS = {'id', 'phase', 'title', 'owner', 'depends_on', 'status', 'evidence',
          'next_action', 'revision', 'lane', 'blocker', 'scope', 'expected_output', 'delegate'}
ID = re.compile(r'^[a-z][a-z0-9_-]{0,79}$')
PHASES = (
    ('discovery', 'Discovery and ownership', [], 'Survey scope, owners and exclusions'),
    ('profile', 'Workflow profile', ['discovery'], 'Describe workflow and choose setup depth'),
    ('architecture', 'Workspace architecture', ['profile'], 'Confirm shared layers and repository boundaries'),
    ('plan', 'Plan and cross-cutting review', ['architecture'], 'Compose plans and check collisions'),
    ('pilot', 'Representative pilot', ['plan'], 'Review, approve and verify one complete pilot'),
    ('install', 'Install approved changes', ['pilot'], 'Show exact final changes for native approval'),
    ('verify', 'Verify installed setup', ['install'], 'Check loading, gate behavior and fresh-reader understanding'),
    ('cleanup', 'Optional cleanup', [], 'Schedule separately when useful'),
)


def _now():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def _text(value, label):
    if not isinstance(value, str) or not value.strip() or len(value) > 16000:
        raise ValueError(f'{label} must be nonempty text of at most 16000 characters')


def _strings(value, label):
    if not isinstance(value, list):
        raise ValueError(f'{label} must be a list')
    for item in value:
        _text(item, label)


def start(workspace):
    _text(workspace, 'workspace')
    return {'version': 1, 'workspace': workspace, 'revision': 1, 'updated_at': _now(),
            'history': [], 'tasks': [
                {'id': key, 'phase': key, 'title': title, 'owner': 'orchestrator',
                 'depends_on': deps, 'status': 'deferred' if key == 'cleanup' else 'proposed',
                 'evidence': [], 'next_action': action, 'revision': 1,
                 'lane': 'cleanup' if key == 'cleanup' else 'setup'}
                for key, title, deps, action in PHASES]}


def validate(state):
    if not isinstance(state, dict) or state.get('version') != 1:
        raise ValueError('unsupported run state version')
    revision = state.get('revision')
    if type(revision) is not int or revision < 1:
        raise ValueError('run revision must be a positive integer')
    _text(state.get('workspace'), 'workspace')
    try:
        stamp = datetime.fromisoformat(state['updated_at'])
        if stamp.tzinfo is None:
            raise ValueError('timezone missing')
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError('updated_at must be an ISO timestamp with timezone') from exc
    tasks = state.get('tasks')
    if not isinstance(tasks, list) or not tasks:
        raise ValueError('run tasks must be a nonempty list')
    index = {}
    for task in tasks:
        if not isinstance(task, dict) or set(task) - FIELDS:
            raise ValueError('invalid run task fields')
        key = task.get('id')
        if not isinstance(key, str) or not ID.fullmatch(key) or key in index:
            raise ValueError('task id must be unique lower-case identifier')
        index[key] = task
        for field in ('phase', 'title', 'owner', 'next_action'):
            _text(task.get(field), f'{key}.{field}')
        for field in ('scope', 'expected_output', 'delegate'):
            if field in task:
                _text(task[field], f'{key}.{field}')
        if task.get('status') not in STATUSES:
            raise ValueError(f'{key}: invalid task status')
        if task.get('lane', 'setup') not in ('setup', 'cleanup'):
            raise ValueError(f'{key}: invalid lane')
        if type(task.get('revision')) is not int or not 1 <= task['revision'] <= revision:
            raise ValueError(f'{key}: invalid task revision')
        for field in ('depends_on', 'evidence'):
            _strings(task.get(field), f'{key}.{field}')
        if len(set(task['depends_on'])) != len(task['depends_on']):
            raise ValueError(f'{key}: repeated dependency')
        blocker = task.get('blocker')
        if task['status'] == 'blocked' and not isinstance(blocker, dict):
            raise ValueError(f'{key}: blocked task requires blocker owner and resume target')
        if blocker is not None:
            if not isinstance(blocker, dict) or set(blocker) - {'owner', 'reason', 'resume_target', 'fix_revision'}:
                raise ValueError(f'{key}: invalid blocker')
            for field in ('owner', 'reason', 'resume_target'):
                _text(blocker.get(field), f'{key}.blocker.{field}')
            if 'fix_revision' in blocker:
                _text(blocker['fix_revision'], f'{key}.blocker.fix_revision')
        if task['status'] == 'verified':
            if task['revision'] != revision:
                raise ValueError(f'{key}: verified result must match current plan revision')
            if not task['evidence']:
                raise ValueError(f'{key}: verified task requires evidence')
    visiting, visited = set(), set()

    def visit(key):
        if key in visiting:
            raise ValueError('task dependency cycle')
        if key in visited:
            return
        visiting.add(key)
        for dep in index[key]['depends_on']:
            if dep not in index:
                raise ValueError(f'{key}: unknown dependency {dep}')
            visit(dep)
            if index[key]['status'] == 'verified' and index[dep]['status'] != 'verified':
                raise ValueError(f'{key}: verified task requires verified dependencies')
        visiting.remove(key)
        visited.add(key)

    for key in index:
        visit(key)
    history = state.get('history', [])
    if not isinstance(history, list):
        raise ValueError('run history must be a list')
    for event in history:
        if not isinstance(event, dict) or type(event.get('revision')) is not int:
            raise ValueError('invalid revision history')
        _text(event.get('reason'), 'revision reason')
    return state


def update(state, task):
    """Merge a task patch, retaining IDs and staling dependent result receipts."""
    validate(state)
    if not isinstance(task, dict) or not isinstance(task.get('id'), str):
        raise ValueError('task update requires id')
    updated = copy.deepcopy(state)
    prior = next((t for t in updated['tasks'] if t['id'] == task['id']), None)
    if prior is None:
        candidate = copy.deepcopy(task)
        candidate.setdefault('lane', 'setup')
        updated['tasks'].append(candidate)
    else:
        original = copy.deepcopy(prior)
        if task.get('status') == 'verified' and (original['status'] == 'stale' or original['revision'] != updated['revision']) and not task.get('evidence'):
            raise ValueError('stale verification requires explicit current evidence')
        prior.update(copy.deepcopy(task))
        candidate = prior
        scope_changed = any(original.get(k) != candidate.get(k) for k in (
            'title', 'phase', 'scope', 'depends_on'))
        if scope_changed and original['status'] in ('applied', 'verified') and not (
                task.get('status') == 'verified' and task.get('evidence')):
            candidate['status'] = 'stale'
        if candidate['status'] != 'blocked' and 'blocker' not in task:
            candidate.pop('blocker', None)
        changed = any(original.get(k) != candidate.get(k) for k in (
            'title', 'phase', 'scope', 'depends_on', 'status', 'evidence', 'revision'))
        if changed:
            affected = {candidate['id']}
            while True:
                found = {t['id'] for t in updated['tasks']
                         if any(dep in affected for dep in t['depends_on'])}
                if found <= affected:
                    break
                affected |= found
            for child in updated['tasks']:
                if child['id'] in affected - {candidate['id']} and child['status'] not in (
                        'proposed', 'deferred', 'cancelled'):
                    child['status'] = 'stale'
    # Explicit old revisions are rejected instead of silently rebinding old receipts.
    if 'revision' not in task:
        candidate['revision'] = updated['revision']
    updated['updated_at'] = _now()
    return validate(updated)


def revise(state, reason):
    validate(state)
    _text(reason, 'revision reason')
    updated = copy.deepcopy(state)
    updated['revision'] += 1
    for task in updated['tasks']:
        if task['status'] not in ('deferred', 'cancelled'):
            task['status'] = 'stale'
    updated.setdefault('history', []).append({'revision': updated['revision'], 'reason': reason})
    updated['updated_at'] = _now()
    return validate(updated)


def _current(state):
    setup = [t for t in state['tasks'] if t.get('lane', 'setup') == 'setup']
    for status in ('blocked', 'awaiting_input', 'running', 'applied', 'stale', 'proposed'):
        found = next((t for t in setup if t['status'] == status), None)
        if found:
            return found
    return None


def _details(task):
    rows = [('Owner', task['owner']), ('Plan revision', str(task['revision'])),
            ('Dependencies', ', '.join(task['depends_on']) or 'None'),
            ('Next action', task['next_action'])]
    for field, label in (('scope', 'Scope'), ('expected_output', 'Expected output'), ('delegate', 'Delegate')):
        if field in task:
            rows.append((label, task[field]))
    if task.get('blocker'):
        blocker = task['blocker']
        rows += [('Blocker', blocker['reason']), ('Fix owner', blocker['owner']),
                 ('Resume target', blocker['resume_target'])]
        if blocker.get('fix_revision'):
            rows.append(('Fix revision', blocker['fix_revision']))
    rows += [('Evidence', item) for item in task['evidence']]
    return rows


_STYLE = '''
body{margin:0;font-family:var(--font-sans,system-ui);color:var(--foreground);line-height:1.5}
*{box-sizing:border-box}main{display:grid;gap:16px}h1,h2,p{margin:0;font-size:inherit}
h1,h2,strong,summary{font-weight:500}h1,h2,.task-head strong{overflow-wrap:anywhere}.muted{color:var(--muted-foreground)}
.notice{padding:16px;background:var(--card);color:var(--card-foreground,var(--foreground));border-radius:var(--radius)}
.task{padding:12px 0;border-top:1px solid var(--border)}.task-head{display:flex;justify-content:space-between;gap:12px}
.status{padding:2px 8px;border-radius:var(--radius);background:var(--secondary);color:var(--secondary-foreground);white-space:nowrap}
.task p{margin-top:6px}.task-list{list-style:none;padding:0;margin:0}details{margin-top:8px}
summary{cursor:pointer}summary:focus-visible{outline:2px solid var(--ring);outline-offset:3px}
dl{display:grid;grid-template-columns:130px minmax(0,1fr);gap:6px 12px;margin-bottom:0}dt{color:var(--muted-foreground)}dd{margin:0;overflow-wrap:anywhere;white-space:pre-wrap}
@media(max-width:440px){.task-head{align-items:start;flex-direction:column}dl{grid-template-columns:1fr;gap:3px}dd{margin-bottom:8px}}
'''


def render(state, format='html'):
    validate(state)
    if format not in ('html', 'text'):
        raise ValueError('board format must be html or text')
    current = _current(state)
    needs_input = any(t['status'] == 'awaiting_input' for t in state['tasks'])
    headline = current['title'] if current else 'No active setup work'
    attention = 'Input needed' if needs_input else 'No input needed'
    snapshot = f"Snapshot {state['updated_at']} · plan revision {state['revision']}"
    if format == 'text':
        lines = [f'Digidev setup — {state["workspace"]}', snapshot,
                 f'{headline} · {attention}']
        for task in state['tasks']:
            lane = 'Optional cleanup' if task.get('lane') == 'cleanup' else 'Setup'
            lines.append(f"{lane} / {task['title']} — {task['status']}")
            lines.extend(f'  {label}: {value}' for label, value in _details(task))
        lines.append('Snapshot only. Approvals use native question cards.')
        return '\n'.join(lines) + '\n'
    esc = lambda value: escape(str(value), quote=True)
    parts = ['<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">',
             '<meta name="viewport" content="width=device-width, initial-scale=1">',
             '<title>Digidev setup board</title><style>', _STYLE, '</style></head><body><main>',
             f'<p class="muted">{esc(snapshot)}</p>',
             f'<h1>Digidev setup · {esc(state["workspace"])}</h1>',
             f'<section class="notice" aria-label="Current activity"><h2>{esc(headline)}</h2>',
             f'<p>{attention}</p>']
    if current:
        parts.append(f'<p>Next: {esc(current["next_action"])}</p>')
        if current.get('blocker'):
            parts.append(f'<p>Blocked: {esc(current["blocker"]["reason"])} · owner {esc(current["blocker"]["owner"])}</p>')
    parts.append('</section>')
    for lane, label in (('setup', 'Setup'), ('cleanup', 'Optional cleanup')):
        tasks = [t for t in state['tasks'] if t.get('lane', 'setup') == lane]
        if not tasks:
            continue
        parts.append(f'<section aria-label="{label}"><h2>{label}</h2><ol class="task-list">')
        for task in tasks:
            parts += ['<li class="task"><div class="task-head">',
                      f'<strong>{esc(task["title"])}</strong><span class="status">{esc(task["status"].replace("_", " "))}</span>',
                      '</div><details><summary>Evidence and work details</summary><dl>']
            for name, value in _details(task):
                parts.append(f'<dt>{esc(name)}</dt><dd>{esc(value)}</dd>')
            parts.append('</dl></details></li>')
        parts.append('</ol></section>')
    parts.append('<p class="muted">Snapshot only. Approvals use native question cards.</p></main></body></html>')
    return ''.join(parts)
