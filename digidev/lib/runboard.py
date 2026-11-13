"""Versioned setup state and read-only HTML/text projections.

No function writes files, dispatches work or grants approval. Evidence is a
receipt supplied by the orchestrator, not proof this module independently ran it.
"""
import copy
import re
from datetime import datetime, timezone
from html import escape

STATUSES = ('proposed', 'running', 'awaiting_input', 'blocked', 'applied',
            'verified', 'deferred', 'stale', 'cancelled')
STEP_STATUSES = ('waiting', 'active', 'done')
FIELDS = {'id', 'phase', 'title', 'owner', 'depends_on', 'status', 'evidence',
          'next_action', 'revision', 'lane', 'blocker', 'scope', 'expected_output', 'delegate', 'steps'}
ID = re.compile(r'^[a-z][a-z0-9_-]{0,79}$')
LABELS = {
    'proposed': 'Waiting', 'running': 'In progress', 'awaiting_input': 'Needs you',
    'blocked': 'Blocked', 'applied': 'Applied', 'verified': 'Done',
    'deferred': 'Later', 'stale': 'Needs redo', 'cancelled': 'Cancelled',
}
MARKS = {
    'proposed': '○', 'running': '●', 'awaiting_input': '○', 'blocked': '!',
    'applied': '●', 'verified': '✓', 'deferred': '·', 'stale': '↺', 'cancelled': '–',
}
KINDS = {
    'proposed': 'is-wait', 'running': 'is-now', 'awaiting_input': 'is-ask',
    'blocked': 'is-stop', 'applied': 'is-now', 'verified': 'is-done',
    'deferred': 'is-wait', 'stale': 'is-redo', 'cancelled': 'is-cancel',
}
PHASES = (
    ('discovery', 'Discovery and ownership', [], 'Survey scope, owners and exclusions', (
        ('survey', 'Survey the workspace'), ('owners', 'Confirm who owns what'),
        ('scope', 'Record what is in and out'))),
    ('profile', 'Workflow profile', ['discovery'], 'Describe workflow and choose setup depth', (
        ('describe', 'Invite a workflow description'), ('propose', 'Propose a setup'),
        ('depth', 'Choose recommended, sections, or detail'), ('playback', 'Confirm the playback'))),
    ('architecture', 'Workspace architecture', ['profile'], 'Confirm shared layers and repository boundaries', (
        ('layers', 'Confirm shared and project layers'), ('boundaries', 'Confirm repository boundaries'),
        ('tracking', 'Confirm what stays tracked'))),
    ('plan', 'Plan and cross-cutting review', ['architecture'], 'Compose plans and check collisions', (
        ('compose', 'Compose the plans'), ('collisions', 'Check write-path collisions'),
        ('policy', 'Check shared-policy conflicts'))),
    ('pilot', 'Representative pilot', ['plan'], 'Review, approve and verify one complete pilot', (
        ('review', 'Get a fresh review'), ('approve', 'Approve one complete pilot'),
        ('check', 'Verify that pilot'))),
    ('install', 'Install approved changes', ['pilot'], 'Show exact final changes for native approval', (
        ('preview', 'Show the exact final diffstat'), ('consent', 'Get native approval'),
        ('apply', 'Apply those same bytes'))),
    ('verify', 'Verify installed setup', ['install'], 'Check loading, gate behavior and fresh-reader understanding', (
        ('load', 'Check the instructions load'), ('gate', 'Check the review gate'),
        ('reader', 'Check a fresh reader understands it'))),
    ('cleanup', 'Optional cleanup', [], 'Schedule separately when useful', (
        ('offer', 'Ask whether cleanup is in scope'), ('schedule', 'Leave it for a later run'))),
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


def _blank_steps(steps):
    return [{'id': key, 'title': title, 'status': 'waiting'} for key, title in steps]


def start(workspace):
    _text(workspace, 'workspace')
    return {'version': 1, 'workspace': workspace, 'revision': 1, 'updated_at': _now(),
            'history': [], 'tasks': [
                {'id': key, 'phase': key, 'title': title, 'owner': 'orchestrator',
                 'depends_on': deps, 'status': 'deferred' if key == 'cleanup' else 'proposed',
                 'evidence': [], 'next_action': action, 'revision': 1,
                 'lane': 'cleanup' if key == 'cleanup' else 'setup', 'steps': _blank_steps(steps)}
                for key, title, deps, action, steps in PHASES]}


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
        _validate_steps(task)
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


def _validate_steps(task):
    steps = task.get('steps')
    if steps is None:
        return
    if not isinstance(steps, list):
        raise ValueError(f"{task['id']}: steps must be a list")
    seen, active = set(), 0
    for step in steps:
        if not isinstance(step, dict) or set(step) - {'id', 'title', 'status'}:
            raise ValueError(f"{task['id']}: invalid step")
        key = step.get('id')
        if not isinstance(key, str) or not ID.fullmatch(key) or key in seen:
            raise ValueError(f"{task['id']}: step id must be unique")
        seen.add(key)
        _text(step.get('title'), f"{task['id']}.{key}")
        if step.get('status') not in STEP_STATUSES:
            raise ValueError(f"{task['id']}: invalid step status")
        if step['status'] == 'active':
            active += 1
        if task['status'] == 'verified' and step['status'] != 'done':
            raise ValueError(f"{task['id']}: verified section requires done steps")
    if active > 1:
        raise ValueError(f"{task['id']}: only one step can be in progress")


def _merge_steps(existing, patch):
    if not isinstance(patch, list):
        raise ValueError('steps must be a list')
    known = {step['id']: step for step in existing or []}
    partial = bool(existing) and all(
        isinstance(step, dict) and set(step) <= {'id', 'status'} and step.get('id') in known
        for step in patch)
    if not partial:
        return copy.deepcopy(patch)
    rows = [copy.deepcopy(step) for step in existing]
    by_id = {step['id']: step for step in rows}
    for item in patch:
        by_id[item['id']]['status'] = item['status']
    return rows


def _reset_steps(task):
    for step in task.get('steps', []):
        step['status'] = 'waiting'


def _settle_steps(task):
    steps = task.get('steps')
    if not steps:
        return
    if task['status'] == 'verified':
        for step in steps:
            step['status'] = 'done'
        return
    active = [step for step in steps if step['status'] == 'active']
    if len(active) > 1:
        raise ValueError(f"{task['id']}: only one step can be in progress")
    if task['status'] == 'running' and not active:
        nxt = next((step for step in steps if step['status'] == 'waiting'), None)
        if nxt:
            nxt['status'] = 'active'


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
        if 'steps' in task:
            prior['steps'] = _merge_steps(original.get('steps'), task['steps'])
        candidate = prior
        scope_changed = any(original.get(k) != candidate.get(k) for k in (
            'title', 'phase', 'scope', 'depends_on'))
        if scope_changed and original['status'] in ('applied', 'verified') and not (
                task.get('status') == 'verified' and task.get('evidence')):
            candidate['status'] = 'stale'
            _reset_steps(candidate)
        if candidate['status'] != 'blocked' and 'blocker' not in task:
            candidate.pop('blocker', None)
        lost_verification = original.get('status') == 'verified' and candidate['status'] != 'verified'
        if scope_changed or lost_verification:
            affected = {candidate['id']}
            while True:
                found = {t['id'] for t in updated['tasks']
                         if any(dep in affected for dep in t['depends_on'])}
                if found <= affected:
                    break
                affected |= found
            for child in updated['tasks']:
                if child['id'] not in affected - {candidate['id']}:
                    continue
                scope_invalid = scope_changed and child['status'] not in (
                    'proposed', 'deferred', 'cancelled')
                verification_invalid = lost_verification and child['status'] == 'verified'
                if scope_invalid or verification_invalid:
                    child['status'] = 'stale'
                    _reset_steps(child)
    _settle_steps(candidate)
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
            _reset_steps(task)
    updated.setdefault('history', []).append({'revision': updated['revision'], 'reason': reason})
    updated['updated_at'] = _now()
    return validate(updated)


def _step_views(task):
    steps = task.get('steps') or []
    if task['status'] == 'verified':
        return [(step, 'done') for step in steps]
    return [(step, step['status']) for step in steps]


def gate(state):
    """Say whether the session should continue, ask, stop on a blocker, or finish."""
    validate(state)
    index = {task['id']: task for task in state['tasks']}
    setup = [task for task in state['tasks']
             if task.get('lane', 'setup') == 'setup' and task['status'] != 'cancelled']

    def ready(task):
        return all(index[dep]['status'] == 'verified' for dep in task['depends_on'])

    order = ('running', 'applied', 'stale', 'proposed')
    waiting = [task for task in setup if task['status'] == 'awaiting_input']
    runnable = [task for task in setup if task['status'] in order and ready(task)]
    runnable.sort(key=lambda task: order.index(task['status']))
    blocked = [task for task in setup if task['status'] == 'blocked']
    done = [task for task in setup if task['status'] == 'verified']
    if waiting:
        current, verdict = waiting[0], 'awaiting_input'
    elif runnable:
        current, verdict = runnable[0], 'continue'
    elif blocked:
        current, verdict = blocked[0], 'blocked'
    elif len(done) == len(setup):
        current, verdict = None, 'complete'
    else:
        current = next((task for task in setup if task['status'] != 'verified'), None)
        verdict = 'complete' if current is None else 'continue'
    views = _step_views(current) if current else []
    pending = next((step for step, view in views if view != 'done'), None)
    return {
        'verdict': verdict,
        'done': len(done),
        'total': len(setup),
        'task': None if current is None else current['title'],
        'task_id': None if current is None else current['id'],
        'status': None if current is None else current['status'],
        'step': None if pending is None else pending['title'],
        'step_done': sum(view == 'done' for _, view in views),
        'step_total': len(views),
        'next_action': None if current is None else current['next_action'],
        'blocker': None if current is None else current.get('blocker'),
    }


def format_gate(state):
    info = gate(state)
    lines = [f"verdict: {info['verdict']}",
             f"progress: {info['done']} of {info['total']} setup sections verified"]
    if info['task']:
        lines.append(f"current: {info['task']} · {LABELS[info['status']]} ({info['status']})")
    if info['step_total']:
        lines.append(f"steps: {info['step_done']} of {info['step_total']} done")
    if info['step']:
        lines.append(f"step: {info['step']}")
    if info['next_action'] and info['verdict'] != 'complete':
        lines.append(f"next: {info['next_action']}")
    if info['verdict'] == 'continue':
        lines.append('do this step before ending the turn')
    elif info['verdict'] == 'awaiting_input':
        lines.append('stop and ask on one card')
    elif info['verdict'] == 'blocked' and info.get('blocker'):
        blocker = info['blocker']
        lines.append(
            f"stop: {blocker['reason']} · owner {blocker['owner']} · resume {blocker['resume_target']}")
    elif info['verdict'] == 'blocked':
        lines.append('stop: blocked')
    else:
        lines.append('stop: setup is verified')
    return '\n'.join(lines) + '\n'


def _progress(info):
    if info['verdict'] == 'complete':
        return f"{info['done']} of {info['total']} done · setup verified"
    parts = [f"{info['done']} of {info['total']} done"]
    if info['task']:
        parts.append(info['task'])
        parts.append(LABELS[info['status']])
    if info['step']:
        parts.append(info['step'])
    return ' · '.join(parts)


def _details(task):
    rows = [('Status', task['status']), ('Owner', task['owner']),
            ('Plan revision', str(task['revision'])),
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
body{margin:0;font-family:var(--font-sans,system-ui);color:var(--foreground);line-height:1.45}
*{box-sizing:border-box}main{display:grid;gap:14px}h1,p{margin:0}
h1{font-size:1.05rem;font-weight:500}
.meta,summary{color:var(--muted-foreground)}summary{cursor:pointer}
summary:focus-visible{outline:2px solid var(--ring);outline-offset:3px}
.rail,.steps{list-style:none;margin:0;padding:0}
.phase{position:relative;padding:0 0 16px 28px}
.phase:before{content:"";position:absolute;left:7px;top:18px;bottom:0;border-left:1px solid var(--border)}
.phase:last-child:before{content:none}
.dot,.tick{display:grid;place-items:center;border-radius:8px;line-height:1;background:var(--background)}
.dot{position:absolute;left:0;top:2px;width:16px;height:16px;border:1.5px solid var(--foreground);font-size:10px}
.row{display:flex;justify-content:space-between;gap:12px;align-items:baseline}
.row strong{font-weight:500;overflow-wrap:anywhere}.state{white-space:nowrap;color:var(--muted-foreground);font-size:.85rem}
.phase.is-current .row strong{font-weight:560}
.steps{margin-top:6px}.steps li{position:relative;padding:2px 0 2px 22px}
.tick{position:absolute;left:0;top:5px;width:12px;height:12px;border:1.5px solid var(--muted-foreground);font-size:8px;color:var(--muted-foreground)}
.is-done>.dot,.steps .is-done .tick{background:var(--foreground);color:var(--background);border-color:var(--foreground)}
.is-now>.dot,.steps .is-now .tick{background:var(--foreground);color:var(--background);border-color:var(--foreground)}
.is-wait>.dot,.is-ask>.dot{border-color:var(--muted-foreground);color:var(--muted-foreground)}
.is-stop>.dot,.is-redo>.dot{border-color:var(--foreground)}
.steps .is-done{color:var(--muted-foreground)}
details{margin-top:6px}
dl{display:grid;grid-template-columns:8.5rem minmax(0,1fr);gap:4px 12px;margin:8px 0 0}
dt{color:var(--muted-foreground)}dd{margin:0;overflow-wrap:anywhere;white-space:pre-wrap}
@media(max-width:440px){.row{flex-direction:column;align-items:start;gap:2px}dl{grid-template-columns:1fr}dd{margin-bottom:6px}}
'''
_TEXT_MARK = {
    'proposed': '[ ]', 'running': '[~]', 'awaiting_input': '[?]', 'blocked': '[!]',
    'applied': '[~]', 'verified': '[x]', 'deferred': '[-]', 'stale': '[~]', 'cancelled': '[-]',
}
_STEP_MARK = {'done': '[x]', 'active': '[~]', 'waiting': '[ ]'}
_STEP_GLYPH = {'done': '✓', 'active': '●', 'waiting': '○'}
_STEP_KIND = {'done': 'is-done', 'active': 'is-now', 'waiting': 'is-wait'}


def render(state, format='html'):
    validate(state)
    if format not in ('html', 'text'):
        raise ValueError('board format must be html or text')
    info = gate(state)
    snapshot = f"Snapshot {state['updated_at']} · plan revision {state['revision']}"
    progress = _progress(info)
    if format == 'text':
        lines = [f'Digidev setup — {state["workspace"]}', progress, snapshot]
        for task in state['tasks']:
            mark = _TEXT_MARK[task['status']]
            title = task['title']
            if task.get('lane') == 'cleanup':
                title = f"Optional cleanup / {title}"
            lines.append(f"{mark} {title} — {LABELS[task['status']]} ({task['status']})")
            for step, view in _step_views(task):
                lines.append(f"    {_STEP_MARK[view]} {step['title']}")
            if task['id'] == info['task_id'] or task.get('blocker') or task.get('evidence'):
                lines.extend(f'  {label}: {value}' for label, value in _details(task))
        lines.append('Snapshot only. Approvals use native question cards.')
        return '\n'.join(lines) + '\n'

    def esc(value):
        return escape(str(value), quote=True)

    parts = ['<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">',
             '<meta name="viewport" content="width=device-width, initial-scale=1">',
             '<title>Digidev setup board</title><style>', _STYLE, '</style></head><body><main>',
             f'<h1>Digidev setup · {esc(state["workspace"])}</h1>',
             f'<p class="meta">{esc(progress)}</p>',
             f'<p class="meta">{esc(snapshot)}</p>']
    for lane, label in (('setup', 'Setup'), ('cleanup', 'Optional cleanup')):
        tasks = [task for task in state['tasks'] if task.get('lane', 'setup') == lane]
        if not tasks:
            continue
        parts.append(f'<section aria-label="{esc(label)}"><ol class="rail">')
        for task in tasks:
            kind = KINDS[task['status']]
            current = ' is-current' if task['id'] == info['task_id'] else ''
            parts.append(
                f'<li class="phase {kind}{current}"><span class="dot" aria-hidden="true">{MARKS[task["status"]]}</span>'
                f'<div class="row"><strong>{esc(task["title"])}</strong>'
                f'<span class="state">{esc(LABELS[task["status"]])}</span></div>')
            if task.get('steps'):
                parts.append('<ol class="steps">')
                for step, view in _step_views(task):
                    parts.append(
                        f'<li class="{_STEP_KIND[view]}"><span class="tick" aria-hidden="true">{_STEP_GLYPH[view]}</span>'
                        f'{esc(step["title"])}</li>')
                parts.append('</ol>')
            if task['id'] == info['task_id'] or task.get('blocker') or task.get('evidence') or any(
                    field in task for field in ('scope', 'expected_output', 'delegate')):
                parts.append('<details><summary>Details</summary><dl>')
                for name, value in _details(task):
                    parts.append(f'<dt>{esc(name)}</dt><dd>{esc(value)}</dd>')
                parts.append('</dl></details>')
            parts.append('</li>')
        parts.append('</ol></section>')
    parts.append('<p class="meta">Snapshot only. Approvals use native question cards.</p></main></body></html>')
    return ''.join(parts)
