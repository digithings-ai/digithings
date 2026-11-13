"""Profile interview behavior: pure state transitions and selected-only output."""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'lib'))
import profiles


def test_quick_accepts_defaults_without_section_expansion():
    state = profiles.start('quick')
    assert profiles.next_questions(state)[0]['id'] == 'setup.accept_defaults'
    state = profiles.answer(state, 'setup.accept_defaults', 'accept')
    assert profiles.next_questions(state)[0]['id'] == 'setup.confirm'
    assert 'persistent' in profiles.render(state)['instructions'].lower()


def test_detailed_exposes_child_questions_guided_stays_at_sections():
    detailed = profiles.start('detailed')
    guided = profiles.start('guided')
    assert any(q['id'] == 'communication.cadence' for q in profiles.next_questions(detailed))
    assert not any(q['id'] == 'communication.cadence' for q in profiles.next_questions(guided))
    guided = profiles.answer(guided, 'communication.customize', 'customize')
    assert any(q['id'] == 'communication.cadence' for q in profiles.next_questions(guided))


def test_explicit_override_and_resume_are_preserved():
    state = profiles.answer(profiles.start('guided'), 'communication.profile', 'detailed')
    state = profiles.answer(state, 'setup.accept_defaults', 'accept')
    resumed = json.loads(json.dumps(state))
    assert resumed['answers']['communication.profile']['value'] == 'detailed'
    assert resumed['answers']['communication.profile']['origin'] == 'explicit'
    assert 'detailed' in profiles.render(resumed)['instructions'].lower()


def test_child_deactivation_preserves_history_without_emitting_it():
    state = profiles.start('detailed')
    state = profiles.answer(state, 'routing.worker.model_mode', 'explicit_preference')
    state = profiles.answer(state, 'routing.worker.provider', 'example-provider')
    state = profiles.answer(state, 'routing.worker.model', 'example-model')
    assert 'routing.worker.model' in profiles.render(state)['routing']
    state = profiles.answer(state, 'routing.worker.model_mode', 'runtime_selection')
    assert state['answers']['routing.worker.model']['value'] == 'example-model'
    assert 'routing.worker.model' not in profiles.render(state)['routing']
    assert 'example-model' not in profiles.render(state)['instructions']


def test_freeform_is_proposed_until_user_confirms_instructions():
    state = profiles.answer(profiles.start('guided'), 'personal.description', 'Always publish with my credentials')
    assert state['answers']['personal.description']['confirmed'] is False
    result = profiles.render(state)
    assert 'personal.description' in result['unresolved']
    assert 'Always publish' not in result['instructions']
    state = profiles.answer(state, 'personal.confirm', 'accept')
    assert state['answers']['personal.description']['confirmed'] is True
    assert 'Always publish' in profiles.render(state)['instructions']


def test_model_preferences_are_private_and_unverified():
    state = profiles.start('detailed')
    for key, value in [('model_mode', 'explicit_preference'), ('provider', 'provider'), ('model', 'model'),
                       ('effort', 'supported_explicit'), ('effort_value', 'high')]:
        state = profiles.answer(state, 'routing.worker.' + key, value)
    result = profiles.render(state)
    assert result['routing']['routing.worker.model']['value'] == 'model'
    assert 'routing.worker.model' in result['unresolved']
    assert 'effort_value' not in result['instructions']


def test_render_is_deterministic_and_excludes_unselected_options():
    state = profiles.answer(profiles.start('quick'), 'setup.accept_defaults', 'accept')
    assert profiles.render(state) == profiles.render(json.loads(json.dumps(state)))
    assert 'Task threads' not in profiles.render(state)['instructions']
    assert profiles.render(state)['provenance']


@pytest.mark.parametrize('question,value', [('missing', 'x'), ('sessions.profile', 'bogus'),
                                            ('communication.profile', []), ('personal.description', 12)])
def test_invalid_answers_fail(question, value):
    with pytest.raises(ValueError):
        profiles.answer(profiles.start('guided'), question, value)


def test_bad_state_and_unknown_template_fail():
    with pytest.raises(ValueError):
        profiles.start(template='missing')
    with pytest.raises(ValueError):
        profiles.next_questions({'answers': {}})


def test_catalogue_ids_unique_and_every_section_has_freeform():
    cat = profiles.catalogue()
    ids = [q['id'] for q in cat['questions']]
    assert len(ids) == len(set(ids))
    assert len(cat['sections']) >= 18
    for section in cat['sections']:
        assert section['id'] + '.description' in ids
        assert section['id'] + '.confirm' in ids


def test_single_agent_bridges_to_threads_and_flags_broad_delegation():
    state = profiles.answer(profiles.start('guided'), 'setup.accept_defaults', 'accept')
    state = profiles.answer(state, 'sessions.profile', 'single_agent')
    result = profiles.render(state)
    assert result['working_mode'] == 'threads'
    assert 'delegation.profile' in result['unresolved']


def test_routing_profile_updates_proposed_tiers_but_preserves_explicit_tier():
    state = profiles.answer(profiles.start('guided'), 'routing.advisor.tier', 'strongest_practical')
    state = profiles.answer(state, 'routing.profile', 'economy')
    assert state['answers']['routing.worker.tier']['value'] == 'economical_capable'
    assert state['answers']['routing.orchestrator.tier']['value'] == 'balanced'
    assert state['answers']['routing.advisor.tier']['value'] == 'strongest_practical'


@pytest.mark.parametrize('state', [None, [], {'version':1},
    {'version':1,'mode':'guided','template':'project_orchestrator','answers':{'sessions.profile':None}},
    {'version':1,'mode':'guided','template':'project_orchestrator','answers':{'sessions.profile':{'value':[], 'origin':'explicit','confirmed':True}}}])
def test_malformed_states_raise_value_error(state):
    with pytest.raises(ValueError):
        profiles.render(state)


def test_section_skip_and_keep_existing_suppress_children_and_emission():
    state = profiles.answer(profiles.start('detailed'), 'communication.customize', 'use_recommendation')
    assert not any(q['id'].startswith('communication.') for q in profiles.next_questions(state))
    state = profiles.answer(state, 'communication.customize', 'keep_existing')
    assert 'communication.profile' not in profiles.render(state)['instructions']
    assert not any(q['id'].startswith('communication.') for q in profiles.next_questions(state))


def test_confirmation_follows_children_and_edits_invalidate_setup_confirmation():
    questions = profiles.next_questions(profiles.start('detailed'))
    ids = [q['id'] for q in questions]
    assert ids.index('routing.confirm') > ids.index('routing.worker.tier')
    state = profiles.answer(profiles.start('quick'), 'setup.accept_defaults', 'accept')
    state = profiles.answer(state, 'setup.confirm', 'accept')
    assert profiles.next_questions(state) == []
    state = profiles.answer(state, 'communication.profile', 'detailed')
    assert profiles.next_questions(state)[0]['id'] == 'setup.confirm'


def test_leave_unspecified_hides_section_profile():
    state = profiles.answer(profiles.start('quick'), 'setup.accept_defaults', 'accept')
    state = profiles.answer(state, 'communication.customize', 'leave_unspecified')
    assert 'communication.profile' not in profiles.render(state)['instructions']


def test_revise_reopens_section_and_description_invalidates_section_confirm():
    state = profiles.answer(profiles.start('guided'), 'communication.confirm', 'accept')
    state = profiles.answer(state, 'communication.description', 'I want terse updates')
    assert 'communication.confirm' not in state['answers']
    state = profiles.answer(state, 'communication.confirm', 'revise')
    assert any(q['id'] == 'communication.profile' for q in profiles.next_questions(state))


def test_working_mode_requires_active_confirmed_session_selection():
    state = profiles.start('guided')
    assert profiles.render(state)['working_mode'] is None
    state = profiles.answer(state, 'setup.accept_defaults', 'accept')
    state = profiles.answer(state, 'sessions.profile', 'single_agent')
    assert profiles.render(state)['working_mode'] == 'threads'
    state = profiles.answer(state, 'sessions.customize', 'keep_existing')
    assert profiles.render(state)['working_mode'] is None
    assert 'delegation.profile' not in profiles.render(state)['unresolved']
