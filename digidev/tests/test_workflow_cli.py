"""Read-only workflow CLI and persisted run state integration."""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

BIN = Path(__file__).resolve().parents[1] / 'bin' / 'digidev'
sys.path.insert(0,str(BIN.parents[1]/'lib'))


def cli(home,*args):
    return subprocess.run([sys.executable,str(BIN),'profile',*args],env=dict(os.environ,HOME=str(home),DIGIDEV_HOME=str(home/'store')),capture_output=True,text=True)


def test_default_entry_and_mode_selection(tmp_path):
    r=cli(tmp_path,'start')
    assert r.returncode==0,r.stderr
    state=tmp_path/'profile.json'
    state.write_text(r.stdout)
    r=cli(tmp_path,'next',str(state))
    assert r.returncode==0,r.stderr
    assert any(q['id']=='goals.description' for q in json.loads(r.stdout))
    r=cli(tmp_path,'answer',str(state),'--question','goals.description','--value','{"skip":true}')
    assert r.returncode==0,r.stderr
    state.write_text(r.stdout)
    r=cli(tmp_path,'next',str(state))
    assert r.returncode==0,r.stderr
    assert any(q['id']=='setup.mode' for q in json.loads(r.stdout))
    r=cli(tmp_path,'set-mode',str(state),'--mode','quick')
    assert r.returncode==0,r.stderr
    assert json.loads(r.stdout)['mode']=='quick'
    assert not (tmp_path/'store').exists()


def test_run_start_and_two_presentations_are_read_only(tmp_path):
    r=cli(tmp_path,'run-start','--workspace',str(tmp_path))
    assert r.returncode==0,r.stderr
    state=tmp_path/'run.json'
    state.write_text(r.stdout)
    original=state.read_bytes()
    for fmt in ('html','text'):
        r=cli(tmp_path,'run-render',str(state),'--format',fmt)
        assert r.returncode==0,r.stderr
        assert 'Discovery' in r.stdout or 'discovery' in r.stdout
    assert original==state.read_bytes()
    gate=cli(tmp_path,'run-gate',str(state))
    assert gate.returncode==0,gate.stderr
    assert 'verdict: continue' in gate.stdout
    assert 'Survey the workspace' in gate.stdout
    assert original==state.read_bytes()
    assert not (tmp_path/'store').exists()


def test_malformed_run_record_is_refused():
    import actions
    with pytest.raises(actions.ActionError,match='run_state'):
        actions.validate([{'type':'answer','name':'run_state','value':'{}','why':'test'}])


def test_composed_plans_reject_shared_write_path(tmp_path):
    target=tmp_path/'shared.md'
    plans=[]
    for name in ('a','b'):
        plan=tmp_path/(name+'.json')
        plan.write_text(json.dumps([{'type':'write','path':str(target),'content':name,'why':'test'}]))
        plans.append(str(plan))
    r=cli(tmp_path,'check-plans',*plans)
    assert r.returncode==2
    assert 'same write path' in r.stderr
    assert not target.exists()


def test_run_record_apply_undo_roundtrip(tmp_path,monkeypatch):
    import actions
    import runboard
    import store
    monkeypatch.setenv('HOME',str(tmp_path))
    monkeypatch.setenv('DIGIDEV_HOME',str(tmp_path/'store'))
    state=runboard.start(str(tmp_path))
    plan=tmp_path/'plan.json'
    plan.write_text(json.dumps([{'type':'answer','name':'run_state','value':json.dumps(state),'why':'save setup progress'}]))
    actions.dry_run(plan)
    run=actions.apply(plan)
    assert json.loads(store.answer(None,'run_state'))==state
    actions.undo(run)
    assert store.answer(None,'run_state') is None
