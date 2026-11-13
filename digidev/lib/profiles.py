"""Pure, versioned profile interview operations; persistence uses existing apply plans.

Freeform interpretation belongs to the interviewing agent. Raw descriptions remain
private evidence, never executable instructions or implicit authorization.
"""
import copy
import json
from pathlib import Path

CATALOGUE = Path(__file__).resolve().parents[1] / 'profiles' / 'catalogue.json'
MODES = ('quick', 'guided', 'detailed', 'adjust')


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
    index = _index()
    for key, record in state['answers'].items():
        if key not in index or not isinstance(record, dict):
            raise ValueError(f'invalid profile answer {key}')
        if record.get('origin') not in ('explicit', 'template', 'inferred', 'existing', 'recommended'):
            raise ValueError(f'invalid answer origin for {key}')
        if type(record.get('confirmed')) is not bool:
            raise ValueError(f'invalid confirmation for {key}')
        _validate_value(index[key], record.get('value'))
    return state


def start(mode='guided', template='project_orchestrator'):
    """Create proposed template values. Accepting them is a separate operation."""
    cat = catalogue()
    if mode not in MODES or template not in cat['templates']:
        raise ValueError('unknown profile mode or template')
    return {'version': cat['version'], 'mode': mode, 'template': template,
            'answers': {key: {'value': value, 'origin': 'template', 'confirmed': False}
                        for key, value in cat['templates'][template]['values'].items()}}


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
        for record in updated['answers'].values():
            if record['origin'] == 'template':
                record['confirmed'] = True
    if question_id.endswith('.confirm') and question_id != 'setup.confirm' and value == 'accept':
        section = question['section']
        for key, record in updated['answers'].items():
            if key.startswith(section + '.'):
                record['confirmed'] = True
    if question_id.endswith('.customize') and value == 'use_recommendation':
        section = question['section']
        for key, record in updated['answers'].items():
            if key.startswith(section + '.') and record['origin'] == 'template':
                record['confirmed'] = True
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
    if state['mode'] == 'quick' and _value(state, 'setup.accept_defaults') != 'accept':
        return [copy.deepcopy(index['setup.accept_defaults'])]
    for question in catalogue()['questions']:
        key, depth, section = question['id'], question['depth'], question['section']
        if section == 'setup' or not _active(state, question):
            continue
        record = state['answers'].get(key)
        if record and record['confirmed']:
            continue
        control = _value(state, section + '.customize')
        expanded = (state['mode'] == 'detailed' and control != 'use_recommendation') or control == 'customize'
        if state['mode'] == 'quick' and not expanded:
            continue
        if depth == 'freeform' and not expanded:
            continue
        if depth in ('detail', 'confirmation') and not expanded:
            continue
        item = copy.deepcopy(question)
        item['recommended'] = record['value'] if record else question.get('default')
        pending.append(item)
    section_order = {s['id']: i for i, s in enumerate(catalogue()['sections'])}
    pending.sort(key=lambda q: (section_order.get(q['section'], -1),
                               0 if q['depth'] == 'freeform' else 2 if q['depth'] == 'confirmation' else 1))
    if not pending and _value(state, 'setup.confirm') != 'accept':
        pending.append(copy.deepcopy(index['setup.confirm']))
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
        if record and record['origin'] == 'explicit':
            continue
        value = record['value'] if record else question.get('default')
        if question['depth'] == 'freeform':
            value = {'skip': True}
        if value is None:
            continue
        updated['answers'][key] = {'value': copy.deepcopy(value), 'origin': 'recommended', 'confirmed': True}
    updated['answers'].pop('setup.confirm', None)
    return updated
