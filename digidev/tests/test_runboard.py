"""Run state is the single source for HTML/text and resumption."""
import copy
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'lib'))
import runboard


def verified(state, task_id):
    return runboard.update(state, {'id': task_id, 'status': 'verified',
                                  'evidence': ['check command exited 0']})


def test_start_has_stable_setup_phases_and_separate_optional_cleanup():
    state = runboard.start('/workspace')
    assert state['revision'] == 1
    assert [t['id'] for t in state['tasks']] == [
        'discovery', 'profile', 'architecture', 'plan', 'pilot', 'install', 'verify', 'cleanup']
    cleanup = state['tasks'][-1]
    assert cleanup['lane'] == 'cleanup' and cleanup['status'] == 'deferred'
    assert 'cleanup' not in state['tasks'][-2]['depends_on']
    assert runboard.validate(state) == state


def test_transition_is_pure_and_verification_requires_evidence_and_dependencies():
    state = runboard.start('/workspace')
    before = copy.deepcopy(state)
    with pytest.raises(ValueError, match='evidence'):
        runboard.update(state, {'id': 'discovery', 'status': 'verified'})
    with pytest.raises(ValueError, match='depend'):
        verified(state, 'profile')
    changed = verified(state, 'discovery')
    assert state == before
    assert changed['tasks'][0]['status'] == 'verified'
    assert verified(changed, 'profile')['tasks'][1]['status'] == 'verified'


def test_blocker_has_owner_and_resume_target_and_is_visible_in_both_views():
    state = runboard.start('/workspace')
    with pytest.raises(ValueError, match='blocker'):
        runboard.update(state, {'id': 'discovery', 'status': 'blocked'})
    state = runboard.update(state, {'id': 'discovery', 'status': 'blocked', 'blocker': {
        'owner': 'kit-maintainer', 'reason': 'unsupported workspace loader',
        'resume_target': 'setup-session', 'fix_revision': 'abc123'}})
    for format in ('html', 'text'):
        view = runboard.render(state, format)
        assert 'unsupported workspace loader' in view
        assert 'kit-maintainer' in view and 'setup-session' in view


def test_changed_parent_invalidates_transitive_results():
    state = verified(runboard.start('/workspace'), 'discovery')
    state = verified(state, 'profile')
    state = verified(state, 'architecture')
    changed = runboard.update(state, {'id': 'discovery', 'title': 'Resurvey narrowed scope'})
    assert changed['tasks'][1]['status'] == 'stale'
    assert changed['tasks'][2]['status'] == 'stale'
    assert changed['tasks'][-1]['status'] == 'deferred'


def test_revise_stales_prior_results_and_rejects_old_revision_verification():
    state = verified(runboard.start('/workspace'), 'discovery')
    changed = runboard.revise(state, 'workspace architecture changed')
    assert changed['revision'] == 2
    assert changed['tasks'][0]['status'] == 'stale'
    assert changed['tasks'][-1]['status'] == 'deferred'
    assert 'workspace architecture changed' in changed['history'][-1]['reason']
    with pytest.raises(ValueError, match='revision'):
        runboard.update(changed, {'id': 'discovery', 'revision': 1,
                                 'status': 'verified', 'evidence': ['old result']})


def test_html_escapes_task_content_and_text_agrees_without_approval_controls():
    state = runboard.update(runboard.start('/workspace'), {
        'id': 'discovery', 'title': '<script>alert(1)</script>',
        'owner': '\"><img src=x onerror=alert(1)>', 'next_action': 'Review scope & exclusions'})
    html = runboard.render(state)
    text = runboard.render(state, 'text')
    assert '<script>' not in html and '<img' not in html
    assert '&lt;script&gt;' in html and '&lt;img' in html
    assert '<details>' in html and '<summary>' in html
    assert '<button' not in html and '<form' not in html
    assert 'Review scope & exclusions' in text
    assert 'Review scope &amp; exclusions' in html
    assert 'Snapshot' in html and 'Snapshot' in text
    assert 'proposed' in html and 'proposed' in text
    assert '%' not in html
    assert runboard.render(state) == html


@pytest.mark.parametrize('mutation', [
    lambda s: s.update(tasks=[]),
    lambda s: s.update(revision=True),
    lambda s: s['tasks'][0].update(status='done'),
    lambda s: s['tasks'][0].update(depends_on=['missing']),
    lambda s: s['tasks'][0].update(depends_on=['profile']),
    lambda s: s['tasks'][0].update(evidence='not a list'),
    lambda s: s['tasks'][0].update(owner=None),
])
def test_invalid_serialized_state_is_value_error(mutation):
    state = runboard.start('/workspace')
    mutation(state)
    with pytest.raises(ValueError):
        runboard.validate(state)


def test_unknown_task_id_can_be_added_but_existing_id_cannot_be_renamed():
    state = runboard.start('/workspace')
    state = runboard.update(state, {'id': 'loader-check', 'phase': 'verify', 'title': 'Check harness loader',
        'owner': 'tester', 'depends_on': ['install'], 'status': 'proposed',
        'evidence': [], 'next_action': 'Run loader check', 'revision': 1})
    assert state['tasks'][-1]['id'] == 'loader-check'
    with pytest.raises(ValueError):
        runboard.update(state, {'id': 'unknown'})


def test_scope_change_invalidates_own_verification_until_fresh_evidence():
    state = verified(runboard.start('/workspace'), 'discovery')
    changed = runboard.update(state, {'id': 'discovery', 'scope': 'Different repository set'})
    assert changed['tasks'][0]['status'] == 'stale'


def test_stale_result_needs_explicit_current_evidence():
    state = runboard.update(runboard.start('/workspace'), {'id': 'discovery', 'status': 'verified', 'evidence': ['old receipt']})
    state = runboard.revise(state, 'changed scope')
    with pytest.raises(ValueError, match='evidence'):
        runboard.update(state, {'id': 'discovery', 'status': 'verified'})
