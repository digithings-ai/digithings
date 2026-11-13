"""Profile CLI is a read-only JSON adapter; accepted state uses apply/undo."""
import json
import os
import subprocess
import sys
from pathlib import Path

BIN = Path(__file__).resolve().parents[1] / 'bin' / 'digidev'


def run(home, *args):
    return subprocess.run([sys.executable, str(BIN), 'profile', *args],
                          env=dict(os.environ, HOME=str(home), DIGIDEV_HOME=str(home / 'store')),
                          capture_output=True, text=True)


def test_roundtrip_and_no_store_mutation(tmp_path):
    result = run(tmp_path, 'start', '--mode', 'detailed')
    assert result.returncode == 0, result.stderr
    state = tmp_path / 'state.json'
    state.write_text(result.stdout)
    before = state.read_bytes()
    result = run(tmp_path, 'next', str(state))
    assert result.returncode == 0, result.stderr
    assert isinstance(json.loads(result.stdout), list)
    result = run(tmp_path, 'answer', str(state), '--question', 'setup.accept_defaults', '--value', '"accept"')
    assert result.returncode == 0, result.stderr
    state.write_text(result.stdout)
    result = run(tmp_path, 'render', str(state))
    assert result.returncode == 0, result.stderr
    assert 'instructions' in json.loads(result.stdout)
    assert not (tmp_path / 'store').exists()
    assert before


def test_bad_state_and_answer_are_usage_errors(tmp_path):
    state = tmp_path / 'state.json'
    state.write_text('[]')
    result = run(tmp_path, 'next', str(state))
    assert result.returncode == 2
    assert 'Traceback' not in result.stderr
    state.write_text('{}')
    result = run(tmp_path, 'answer', str(state), '--question', 'unknown', '--value', '{')
    assert result.returncode == 2
    assert 'Traceback' not in result.stderr


def test_catalogue_is_json(tmp_path):
    result = run(tmp_path, 'catalogue')
    assert result.returncode == 0, result.stderr
    assert isinstance(json.loads(result.stdout), dict)


def test_profile_state_persistence_requires_valid_schema(tmp_path):
    sys.path.insert(0, str(BIN.parents[1] / 'lib'))
    import actions
    import pytest
    with pytest.raises(actions.ActionError, match='profile_setup'):
        actions.validate([{'type': 'answer', 'name': 'profile_setup',
                          'value': '{"unexpected": true}', 'why': 'test'}])


def test_profile_state_uses_existing_apply_undo(tmp_path, monkeypatch):
    sys.path.insert(0, str(BIN.parents[1] / 'lib'))
    import actions
    import profiles
    import store
    home = tmp_path / 'home'
    home.mkdir()
    monkeypatch.setenv('HOME', str(home))
    monkeypatch.setenv('DIGIDEV_HOME', str(home / '.digidev'))
    state = profiles.answer(profiles.start(mode='quick'), 'setup.accept_defaults', 'accept')
    plan = home / 'plan.json'
    plan.write_text(json.dumps([{'type': 'answer', 'name': 'profile_setup',
                                'value': json.dumps(state), 'why': 'accepted interview'}]))
    actions.dry_run(plan)
    run_id = actions.apply(plan)
    assert json.loads(store.answer(None, 'profile_setup')) == state
    actions.undo(run_id)
    assert store.answer(None, 'profile_setup') is None
