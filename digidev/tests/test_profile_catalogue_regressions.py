"""Catalogue regressions from the full Detailed acceptance interview."""
import json
from pathlib import Path

CATALOGUE = Path(__file__).resolve().parents[1] / 'profiles' / 'catalogue.json'


def questions():
    return {q['id']: q for q in json.loads(CATALOGUE.read_text())['questions']}


def test_emitted_options_have_actionable_standalone_instructions():
    for question in questions().values():
        if question.get('emit'):
            for option in question['options']:
                assert 'instruction' in option, (question['id'], option['id'])
                if option['id'] not in ('unspecified', 'retain_existing'):
                    assert len(option['instruction'].split()) >= 6, (question['id'], option)
                    assert question['id'] not in option['instruction']


def test_work_types_and_session_scope_allow_multiple_choices():
    for key in ('goals.profile', 'sessions.scope'):
        assert questions()[key]['type'] == 'multiselect'


def test_every_role_offers_live_next_best_fallback():
    for role in ('orchestrator', 'scout', 'worker', 'advisor', 'reviewer', 'mechanical'):
        question = questions()[f'routing.{role}.fallback']
        option = next(o for o in question['options'] if o['id'] == 'next_best')
        assert 'live' in option['instruction']
        assert 'approved' in option['instruction']


def test_subagent_handback_question_requires_evidence_by_default():
    question = questions()['delegation.handback']
    assert question['default'] == 'evidence'
    evidence = next(o for o in question['options'] if o['id'] == 'evidence')
    assert 'exit codes' in evidence['instruction']
