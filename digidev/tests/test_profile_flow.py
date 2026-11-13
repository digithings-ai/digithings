"""Adaptive interview entry, proposal acceptance and legacy resumption."""
import copy
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'lib'))
import profiles


def proposal(key='communication.profile', value='brief', uncertainty='low', **extra):
    return dict(question_id=key, value=value, rationale='User asked for concise updates.',
                source='Confirmed workflow summary', uncertainty=uncertainty, **extra)


def test_new_entry_offers_description_then_explicit_mode_choice():
    state = profiles.start()
    assert profiles.next_questions(state)[0]['id'] == 'goals.description'
    state = profiles.answer(state, 'goals.description', {'skip': True})
    card = profiles.next_questions(state)[0]
    assert card['id'] == 'setup.mode'
    assert card['recommended'] == 'quick'
    assert card['reason']
    state = profiles.answer(state, 'setup.mode', 'guided')
    assert state['mode'] == 'guided'
    assert profiles.next_questions(state)[0]['section'] != 'setup'


def test_explicit_modes_and_old_states_do_not_restart_entry():
    for mode in ('quick', 'guided', 'detailed'):
        state = profiles.start(mode)
        assert not state.get('entry_pending')
        assert profiles.next_questions(json.loads(json.dumps(state)))[0]['id'] != 'setup.mode'


def test_proposals_stay_unconfirmed_with_reasons_and_preserve_explicit_overrides():
    state = profiles.answer(profiles.start('guided'), 'communication.profile', 'detailed')
    state = profiles.propose(state, [proposal(), proposal('planning.profile', 'milestones')])
    assert state['answers']['communication.profile']['value'] == 'detailed'
    record = state['answers']['planning.profile']
    assert record['origin'] == 'inferred' and not record['confirmed']
    assert record['rationale'] and record['source']
    assert 'planning.profile' in profiles.render(state)['unresolved']
    assert profiles.next_questions(state)[0]['reason']


def test_quick_accepts_low_uncertainty_proposals_but_asks_material_gaps():
    state = profiles.propose(profiles.start('quick'), [proposal(),
        proposal('planning.profile', 'milestones', 'high', material=True)])
    state = profiles.answer(state, 'setup.accept_defaults', 'accept')
    assert state['answers']['communication.profile']['confirmed']
    assert state['answers']['communication.profile']['value'] == 'brief'
    assert not state['answers']['planning.profile']['confirmed']
    assert [q['id'] for q in profiles.next_questions(state)] == ['planning.profile']
    state = profiles.answer(state, 'planning.profile', 'milestones')
    assert profiles.next_questions(state)[0]['id'] == 'setup.confirm'


def test_accept_section_accepts_proposed_values_and_stops_reasking():
    state = profiles.propose(profiles.start('guided'), [proposal()])
    state = profiles.accept_section(state, 'communication')
    assert state['answers']['communication.profile']['value'] == 'brief'
    assert state['answers']['communication.profile']['confirmed']
    assert not any(q['section'] == 'communication' for q in profiles.next_questions(state))
    assert profiles.render(state)['provenance']['communication.profile']['origin'] == 'inferred'


def test_mode_switch_preserves_answers_and_confirmation():
    state = profiles.answer(profiles.start('quick'), 'setup.accept_defaults', 'accept')
    state = profiles.answer(state, 'setup.confirm', 'accept')
    before = copy.deepcopy(state['answers'])
    state = profiles.answer(state, 'setup.mode', 'detailed')
    assert state['mode'] == 'detailed'
    assert all(state['answers'][key] == value for key, value in before.items())
    assert any(q['depth'] == 'detail' for q in profiles.next_questions(state))


def test_recommendation_depth_tracks_scope_of_uncertainty():
    state = profiles.start()
    state = profiles.answer(state, 'goals.description', {'skip': True})
    state = profiles.propose(state, [proposal('planning.profile', 'milestones', 'high')])
    assert profiles.next_questions(state)[0]['recommended'] == 'guided'
    proposals = []
    for question in profiles.catalogue()['questions']:
        if question['depth'] == 'section':
            proposals.append(proposal(question['id'], question['default'], 'high'))
    state = profiles.propose(state, proposals)
    assert profiles.next_questions(state)[0]['recommended'] == 'detailed'


@pytest.mark.parametrize('value', [None, {}, [dict(question_id='missing', value='x')],
    [proposal(authorize=True)], [proposal(uncertainty='certain')]])
def test_malformed_proposals_fail_without_mutation(value):
    state = profiles.start('guided')
    before = copy.deepcopy(state)
    with pytest.raises(ValueError):
        profiles.propose(state, value)
    assert state == before


def test_quick_surfaces_conflicting_single_agent_and_broad_delegation():
    state = profiles.answer(profiles.start('quick'), 'setup.accept_defaults', 'accept')
    state = profiles.answer(state, 'sessions.profile', 'single_agent')
    cards = profiles.next_questions(state)
    assert cards[0]['id'] == 'delegation.profile'
    assert 'conflict' in cards[0]['reason'].lower()


def test_quick_acceptance_includes_opening_custom_summary():
    state = profiles.answer(profiles.start(), 'goals.description', 'Require evidence-based handoffs.')
    state = profiles.answer(state, 'setup.mode', 'quick')
    state = profiles.answer(state, 'setup.accept_defaults', 'accept')
    assert 'Require evidence-based handoffs.' in profiles.render(state)['instructions']
