"""Pure, versioned profile interview operations; persistence uses existing apply plans.

Freeform interpretation belongs to the interviewing agent. Raw descriptions remain
private evidence, never executable instructions or implicit authorization.
"""
import copy
import json
from pathlib import Path

CATALOGUE = Path(__file__).resolve().parents[1] / 'profiles' / 'catalogue.json'
MODES = ('quick', 'guided', 'detailed', 'adjust')
SETUP_CHOICES = ('a', 'b', 'both')


def catalogue():
    return json.loads(CATALOGUE.read_text(encoding='utf-8'))


def _index():
    return {question['id']: question for question in catalogue()['questions']}


def _validate_value(question, value):
    if question.get('depth') == 'freeform' and value == {'skip': True}:
        return
    if question['type'] == 'multiselect':
        values = [value] if isinstance(value, str) else value
        allowed = [o['id'] for o in question['options']]
        if not isinstance(values, list) or not values or any(not isinstance(v, str) or v not in allowed for v in values) or len(set(values)) != len(values):
            raise ValueError(f"invalid selections for {question['id']}")
    elif question['type'] == 'enum':
        if not isinstance(value, str) or value not in [o['id'] for o in question['options']]:
            raise ValueError(f"invalid option for {question['id']}")
    elif question['type'] == 'list':
        if (not isinstance(value, list) or not value or
                any(not isinstance(item, str) or not item.strip() for item in value) or
                len(set(value)) != len(value)):
            raise ValueError(f"{question['id']} requires a nonempty unique string list")
    elif not isinstance(value, str) or not value.strip() or len(value) > 16000:
        raise ValueError(f"{question['id']} requires nonempty text of at most 16000 characters")


def validate(state):
    """Reject malformed or incompatible serialized state before any operation."""
    if not isinstance(state, dict) or state.get('version') != catalogue()['version']:
        raise ValueError('unsupported profile state version')
    if state.get('mode') not in MODES or state.get('template') not in catalogue()['templates']:
        raise ValueError('invalid profile mode or template')
    if not isinstance(state.get('answers'), dict):
        raise ValueError('profile answers must be an object')
    if 'entry_pending' in state and type(state['entry_pending']) is not bool:
        raise ValueError('entry_pending must be boolean')
    index = _index()
    for key, record in state['answers'].items():
        if key not in index or not isinstance(record, dict):
            raise ValueError(f'invalid profile answer {key}')
        if record.get('origin') not in ('explicit', 'template', 'inferred', 'existing', 'recommended'):
            raise ValueError(f'invalid answer origin for {key}')
        if type(record.get('confirmed')) is not bool:
            raise ValueError(f'invalid confirmation for {key}')
        _validate_value(index[key], record.get('value'))
        if 'uncertainty' in record and record['uncertainty'] not in ('low', 'medium', 'high'):
            raise ValueError(f'invalid uncertainty for {key}')
        if 'material' in record and type(record['material']) is not bool:
            raise ValueError(f'invalid material flag for {key}')
    return state


def start(mode=None, template='project_orchestrator', setup=None):
    """Create proposed template values. Accepting them is a separate operation.

    `setup` pins the setup choice explicitly (a, b or both): 'b' selects the
    local_dashboard template, 'a' and 'both' keep the passed template, so at the
    state level 'both' records the choice and keeps project_orchestrator. Without
    it the default 'a' is recorded as an unconfirmed template answer only.
    """
    cat = catalogue()
    entry_pending = mode is None
    mode = mode or 'guided'
    if setup is not None:
        if setup not in SETUP_CHOICES:
            raise ValueError('setup choice must be a, b or both')
        if setup == 'b':
            template = 'local_dashboard'
    if mode not in MODES or template not in cat['templates']:
        raise ValueError('unknown profile mode or template')
    state = {'version': cat['version'], 'mode': mode, 'template': template,
             'entry_pending': entry_pending,
             'answers': {key: {'value': value, 'origin': 'template', 'confirmed': False}
                         for key, value in cat['templates'][template]['values'].items()}}
    state['answers']['setup.profile'] = (
        {'value': setup, 'origin': 'explicit', 'confirmed': True} if setup is not None
        else {'value': 'a', 'origin': 'template', 'confirmed': False})
    state['setup_choices'] = list(SETUP_CHOICES)
    return state


def honor_mode(state, mode):
    """Apply an explicit mode on a recorded profile. Entry is no longer pending."""
    if mode not in MODES:
        raise ValueError('unknown profile mode or template')
    updated = copy.deepcopy(state)
    updated['mode'] = mode
    updated['entry_pending'] = False
    updated['answers']['setup.mode'] = {'value': mode, 'origin': 'explicit', 'confirmed': True}
    return validate(updated)


def switch_template(prior, mode=None, template='project_orchestrator', setup=None):
    """Rebuild template-origin answers. Explicit confirmed answers stay.

    'b' selects local_dashboard. 'a' and 'both' keep `template`. With no new
    setup choice, the recorded template and choice stay. An omitted mode keeps
    the recorded mode and whether entry is still pending.
    """
    validate(prior)
    choice = setup
    if choice is None:
        current = prior.get('answers', {}).get('setup.profile', {}).get('value')
        choice = current if current in SETUP_CHOICES else None
    if choice == 'b':
        template = 'local_dashboard'
    elif choice is None:
        template = prior.get('template') or template
    fresh = start(mode=mode, template=template, setup=choice)
    if mode is None:
        fresh['mode'] = prior.get('mode', fresh['mode'])
        if 'entry_pending' in prior:
            fresh['entry_pending'] = prior['entry_pending']
    for key, record in prior['answers'].items():
        if key == 'setup.profile' or (key == 'setup.mode' and mode is not None):
            continue
        if isinstance(record, dict) and record.get('origin') == 'explicit' and record.get('confirmed') is True:
            fresh['answers'][key] = copy.deepcopy(record)
    if mode is not None:
        fresh['mode'] = mode
        fresh['entry_pending'] = False
        fresh['answers']['setup.mode'] = {'value': mode, 'origin': 'explicit', 'confirmed': True}
    return validate(fresh)


def _value(state, key):
    record = state['answers'].get(key)
    return record['value'] if record else None


def _active(state, question):
    for condition in question.get('when', []):
        value = _value(state, condition['id'])
        if 'equals' in condition and value != condition['equals']:
            return False
        if 'not' in condition and value == condition['not']:
            return False
    section = question['section']
    control = _value(state, section + '.customize')
    if control in ('leave_unspecified', 'keep_existing') and question['depth'] != 'control':
        return False
    return True


def answer(state, question_id, value):
    """Return a new state; explicit parent changes retain inactive child history."""
    validate(state)
    question = _index().get(question_id)
    if question is None:
        raise ValueError(f'unknown profile question {question_id}')
    _validate_value(question, value)
    updated = copy.deepcopy(state)
    if question_id == 'setup.mode':
        updated['mode'] = value
        updated['entry_pending'] = False
        updated['answers'][question_id] = {'value': value, 'origin': 'explicit', 'confirmed': True}
        return updated
    if question_id == 'setup.profile':
        # Same mapping as start: b selects local_dashboard; a and both keep the
        # primary project_orchestrator template. local_dashboard still shares that
        # template's values until they diverge.
        return switch_template(updated, template='project_orchestrator', setup=value)
    if question_id != 'setup.confirm':
        updated['answers'].pop('setup.confirm', None)
    if question['section'] != 'setup' and not question_id.endswith('.confirm'):
        updated['answers'].pop(question['section'] + '.confirm', None)
    updated['answers'][question_id] = {
        'value': copy.deepcopy(value), 'origin': 'explicit',
        'confirmed': question['type'] in ('enum', 'multiselect') or value == {'skip': True}}
    if question_id.endswith('.confirm') and value in ('revise', 'describe'):
        section = question['section']
        for key, record in updated['answers'].items():
            if key != question_id and (section == 'setup' or key.startswith(section + '.')):
                record['confirmed'] = False
        updated['answers'][question_id]['confirmed'] = False
        if section != 'setup':
            updated['answers'][section + '.customize'] = {'value': 'customize', 'origin': 'explicit', 'confirmed': True}
        elif updated['mode'] == 'quick':
            updated['mode'] = 'guided'
    if question_id == 'setup.accept_defaults' and value == 'accept':
        index = _index()
        for key, record in updated['answers'].items():
            included_summary = index[key]['depth'] == 'freeform' and _active(updated, index[key])
            if (record['origin'] in ('template', 'recommended', 'inferred') or included_summary) and not _needs_decision(record):
                record['confirmed'] = True
    if question_id.endswith('.confirm') and question_id != 'setup.confirm' and value == 'accept':
        section = question['section']
        for key, record in updated['answers'].items():
            if key.startswith(section + '.'):
                record['confirmed'] = True
    if question_id.endswith('.customize') and value == 'use_recommendation':
        return accept_section(updated, question['section'])
    if question_id == 'routing.profile':
        for key, record in updated['answers'].items():
            if key.startswith('routing.') and key.endswith('.tier') and record['origin'] == 'template':
                role = key.split('.')[1]
                tier = ('strongest_practical' if value == 'premium' else
                        'balanced' if value in ('balanced', 'economy') and role == 'orchestrator' else
                        'economical_capable' if value == 'economy' or role in ('scout', 'worker', 'mechanical') else
                        'strongest_practical')
                record['value'] = tier
                record['confirmed'] = False
    if question_id.endswith('.profile'):
        # Answering a section accepts its selected profile, not unrelated defaults.
        updated['answers'][question_id]['confirmed'] = True
    if question_id.endswith('.model') or question_id.endswith('.provider'):
        # Concrete effort settings must be checked again after a model switch.
        prefix = question_id.rsplit('.', 1)[0]
        for key in (prefix + '.effort_value', prefix + '.fallback_order'):
            if key in updated['answers']:
                updated['answers'][key]['confirmed'] = False
    return updated


def next_questions(state):
    """Return ordered pending cards. Caller presents one card at a time."""
    validate(state)
    index = _index()
    pending = []
    if state.get('entry_pending'):
        if 'goals.description' not in state['answers']:
            return [_card(index['goals.description'], None)]
        mode_card = _card(index['setup.mode'], None)
        uncertain = {key.split('.')[0] for key, record in state['answers'].items() if _needs_decision(record)}
        mode_card['recommended'] = ('detailed' if len(uncertain) > len(catalogue()['sections']) // 2 else 'guided' if uncertain else 'quick')
        mode_card['reason'] = ('Uncertainty spans most sections; a detailed review is useful.' if mode_card['recommended'] == 'detailed' else 'Review the sections with unresolved material preferences.' if uncertain else 'Start from the proposed defaults; material gaps can still be resolved individually.')
        return [mode_card]
    if state['mode'] == 'quick' and _value(state, 'setup.accept_defaults') != 'accept':
        return [_card(index['setup.accept_defaults'], None)]
    for question in catalogue()['questions']:
        key, depth, section = question['id'], question['depth'], question['section']
        if section == 'setup' or not _active(state, question):
            continue
        record = state['answers'].get(key)
        conflict = (key == 'delegation.profile' and _accepted(state, 'sessions.profile') == 'single_agent' and _accepted(state, key) == 'broad')
        if record and record['confirmed'] and not conflict:
            continue
        control = _value(state, section + '.customize')
        material = conflict or (record is not None and _needs_decision(record) and not record['confirmed'])
        expanded = (state['mode'] == 'detailed' and control != 'use_recommendation') or control in ('customize', 'describe')
        if state['mode'] == 'quick' and not expanded and not material:
            continue
        if depth == 'freeform' and not expanded and not material:
            continue
        if depth in ('detail', 'confirmation') and not expanded and not material:
            continue
        card = _card(question, record)
        if conflict:
            card['recommended'] = 'on_request'
            card['reason'] = 'Broad delegation conflicts with the accepted single-agent session style.'
        pending.append(card)
    section_order = {s['id']: i for i, s in enumerate(catalogue()['sections'])}
    pending.sort(key=lambda q: (section_order.get(q['section'], -1),
                               0 if q['depth'] == 'freeform' else 2 if q['depth'] == 'confirmation' else 1))
    if not pending and _value(state, 'setup.confirm') != 'accept':
        pending.append(_card(index['setup.confirm'], None))
    return pending


def render(state):
    """Render only accepted portable behavior; private routing remains unverified."""
    validate(state)
    lines, routing, unresolved, provenance = [], {}, [], {}
    for question in catalogue()['questions']:
        key = question['id']
        record = state['answers'].get(key)
        if not record or not _active(state, question):
            continue
        if question.get('depth') == 'freeform':
            if record['value'] == {'skip': True}:
                continue
            if record['confirmed']:
                # These are user-approved instruction summaries, not raw transcripts.
                lines.append(record['value'].strip())
                provenance[key] = {'origin': record['origin'], 'version': state['version']}
            else:
                unresolved.append(key)
            continue
        if question.get('private'):
            if key.startswith('routing.'):
                routing[key] = copy.deepcopy(record)
            if not record['confirmed'] or question.get('runtime_check'):
                unresolved.append(key)
            continue
        if not record['confirmed']:
            if question.get('emit'):
                unresolved.append(key)
            continue
        if question.get('emit'):
            values = record['value'] if isinstance(record['value'], list) else [record['value']]
            for value in values:
                if value == 'unspecified':
                    continue
                option = next(o for o in question['options'] if o['id'] == value)
                instruction = option.get('instruction')
                if instruction:
                    lines.append('- ' + instruction)
                elif instruction is None:
                    unresolved.append(key)
            provenance[key] = {'origin': record['origin'], 'version': state['version']}
    instructions = ''
    if lines:
        instructions = ('# Workflow preferences\n\nApply these within existing authorization and project constraints. '
                        'Delivery, provider and spending preferences do not grant permission.\n\n' +
                        '\n'.join(lines) + '\n')
    def accepted(key):
        record = state['answers'].get(key)
        return (record['value'] if record and record['confirmed'] and
                _active(state, _index()[key]) else None)

    session = accepted('sessions.profile')
    if session == 'single_agent' and accepted('delegation.profile') == 'broad':
        unresolved.append('delegation.profile')
    working_mode = ('orchestrator' if session == 'persistent_orchestrator' else
                    'threads' if session in ('task_threads', 'single_agent') else None)
    return {'instructions': instructions, 'routing': routing, 'working_mode': working_mode,
            'unresolved': sorted(set(unresolved)), 'provenance': provenance}


def accept_recommendations(state):
    """Accept remaining applicable defaults with distinct provenance, preserving explicit answers."""
    validate(state)
    updated = copy.deepcopy(state)
    for question in catalogue()['questions']:
        key = question['id']
        if not _active(updated, question) or key == 'setup.confirm':
            continue
        record = updated['answers'].get(key)
        if record and (record['origin'] == 'explicit' or _needs_decision(record)):
            continue
        value = record['value'] if record else question.get('default')
        if question['depth'] == 'freeform' and not record:
            value = {'skip': True}
        if value is None:
            continue
        accepted = copy.deepcopy(record) if record else {'value': copy.deepcopy(value), 'origin': 'recommended'}
        accepted['confirmed'] = True
        updated['answers'][key] = accepted
    updated['answers'].pop('setup.confirm', None)
    return updated


def _needs_decision(record):
    return record.get('material', False) or record.get('uncertainty') == 'high'


def _card(question, record):
    item = copy.deepcopy(question)
    item['recommended'] = record['value'] if record else question.get('default')
    item['reason'] = (record.get('rationale') if record else None) or 'Suggested by the selected profile; customize if it does not fit.'
    if record and record.get('source'):
        item['source'] = record['source']
    return item


def propose(state, proposals):
    """Attach tentative preferences inferred by the agent; this never grants authority."""
    validate(state)
    if not isinstance(proposals, list):
        raise ValueError('proposals must be a list')
    index = _index()
    checked = []
    for candidate in proposals:
        allowed = {'question_id', 'value', 'rationale', 'source', 'uncertainty', 'material'}
        if not isinstance(candidate, dict) or set(candidate) - allowed:
            raise ValueError('invalid proposal fields')
        key = candidate.get('question_id')
        if not isinstance(key, str) or key not in index or index[key]['section'] == 'setup' or index[key]['depth'] in ('control', 'confirmation'):
            raise ValueError('invalid proposal question')
        _validate_value(index[key], candidate.get('value'))
        for field in ('rationale', 'source'):
            if not isinstance(candidate.get(field), str) or not candidate[field].strip() or len(candidate[field]) > 4000:
                raise ValueError(f'proposal {field} must be nonempty text up to 4000 characters')
        if candidate.get('uncertainty') not in ('low', 'medium', 'high'):
            raise ValueError('invalid proposal uncertainty')
        if 'material' in candidate and type(candidate['material']) is not bool:
            raise ValueError('proposal material must be boolean')
        checked.append(candidate)
    updated = copy.deepcopy(state)
    for candidate in checked:
        key = candidate['question_id']
        existing = updated['answers'].get(key)
        if existing and (existing['origin'] == 'explicit' or existing['confirmed']):
            continue
        updated['answers'][key] = {field: copy.deepcopy(value) for field, value in candidate.items() if field != 'question_id'}
        updated['answers'][key].update(origin='inferred', confirmed=False)
        updated['answers'].pop(key.split('.')[0] + '.confirm', None)
        updated['answers'].pop('setup.confirm', None)
    return updated


def accept_section(state, section):
    """Explicitly accept a section's proposed settings, preserving provenance and exceptions."""
    validate(state)
    if section not in {s['id'] for s in catalogue()['sections']}:
        raise ValueError('unknown profile section')
    updated = copy.deepcopy(state)
    updated['answers'].pop('setup.confirm', None)
    for question in catalogue()['questions']:
        if question['section'] != section or not _active(updated, question):
            continue
        key = question['id']
        record = updated['answers'].get(key)
        value = record['value'] if record else question.get('default')
        if question['depth'] == 'control':
            continue
        if question['depth'] == 'freeform' and not record:
            value = {'skip': True}
        if value is None:
            continue
        accepted = copy.deepcopy(record) if record else {'value': copy.deepcopy(value), 'origin': 'recommended'}
        accepted['confirmed'] = True
        updated['answers'][key] = accepted
    control = _value(state, section + '.customize')
    updated['answers'][section + '.customize'] = {'value': control if control in ('keep_existing', 'leave_unspecified') else 'use_recommendation', 'origin': 'explicit', 'confirmed': True}
    updated['answers'][section + '.confirm'] = {'value': 'accept', 'origin': 'explicit', 'confirmed': True}
    return updated


def _accepted(state, key):
    record = state['answers'].get(key)
    return record['value'] if record and record['confirmed'] and _active(state, _index()[key]) else None
