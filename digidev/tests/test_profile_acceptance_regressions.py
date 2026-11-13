"""Regressions from the real Detailed acceptance interview."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'lib'))
import profiles


def test_confirmed_custom_instructions_survive_render():
    state = profiles.answer(profiles.start(), 'delegation.description',
                            'Return changed files, commands, exit codes and unverified work.')
    assert 'Return changed files' not in profiles.render(state)['instructions']
    state = profiles.answer(state, 'delegation.confirm', 'accept')
    assert 'Return changed files' in profiles.render(state)['instructions']
    assert profiles.render(state)['provenance']['delegation.description']['origin'] == 'explicit'


def test_unspecified_profile_emits_nothing():
    state = profiles.answer(profiles.start(), 'personal.profile', 'unspecified')
    assert 'Unspecified' not in profiles.render(state)['instructions']


def test_optional_descriptions_are_presented_and_can_be_skipped():
    state = profiles.start('detailed')
    assert any(q['id'] == 'goals.description' for q in profiles.next_questions(state))
    state = profiles.answer(state, 'goals.description', {'skip': True})
    assert not any(q['id'] == 'goals.description' for q in profiles.next_questions(state))


def test_bulk_recommendations_keep_explicit_answers_and_distinct_provenance():
    state = profiles.answer(profiles.start('detailed'), 'communication.profile', 'detailed')
    state = profiles.accept_recommendations(state)
    assert state['answers']['communication.profile']['origin'] == 'explicit'
    assert state['answers']['review.blocking']['origin'] == 'recommended'
    assert state['answers']['review.blocking']['confirmed']


def test_bulk_acceptance_preserves_selected_starter():
    state = profiles.accept_recommendations(profiles.start(template='hands_on'))
    assert state['answers']['sessions.profile']['value'] == 'single_agent'
    assert state['answers']['delegation.profile']['value'] == 'on_request'


def test_multiselect_renders_each_selected_work_type_and_legacy_scalar():
    options = next(q for q in profiles.catalogue()['questions'] if q['id'] == 'goals.profile')['options']
    values = [o['id'] for o in options[:2]]
    state = profiles.answer(profiles.start(), 'goals.profile', values)
    output = profiles.render(state)['instructions']
    assert all(o['instruction'] in output for o in options[:2])
    state = profiles.answer(state, 'goals.profile', values[0])
    assert options[0]['instruction'] in profiles.render(state)['instructions']
