#!/usr/bin/env python3
"""The lab pauses Anvil only for the owner's own pause and for Unreal, says why, and lifts only its own pause.

Owner's decision of 29 December 2026. Until then every lab pause ('Monitor delayed' under a build, a monitor error, a
cleanup question) paused Anvil as well and nothing lifted it. Runs the real `anvil pause` and `anvil resume` on a
throwaway state folder: python3 -B anvil_pause_test.py"""
import json,os,stat,sys,tempfile
from pathlib import Path
HERE=Path(__file__).resolve().parent;REPO=HERE.parent.parent
with tempfile.TemporaryDirectory() as t:
    t=Path(t);launcher=t/'anvil'
    launcher.write_text(f'#!/bin/sh\nANVIL_OUT={t}/out PYTHONPATH={REPO} exec python3 -B -m anvil "$@"\n');launcher.chmod(launcher.stat().st_mode|stat.S_IXUSR)
    os.environ['FOUNDRY_ANVIL']=str(launcher)
    sys.path.insert(0,str(HERE/'src'));import anvil_bridge as b,ast,types
    # cycle.py needs the installed base to import; its pause_type is taken from the source as it stands
    tree=ast.parse((HERE/'src/cycle.py').read_text());cycle=types.SimpleNamespace();scope={}
    exec(compile(ast.Module([n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='pause_type'],[]),'cycle.py','exec'),scope)
    cycle.pause_type=scope['pause_type']
    file=t/'out/state/pause'
    def why():return json.loads(file.read_text())['why'] if file.exists() else None
    # which lab pauses reach Anvil
    reach={r:b.pauses_anvil(cycle.pause_type(r)) for r in ('Paused by owner','Unreal detected','Unreal started during resume','Monitor delayed',
           'Monitor error x','Confirm container cleanup','Container cleanup','Recovered saved state','Qualification receipt could not be saved')}
    assert [r for r,v in reach.items() if v]==['Paused by owner','Unreal detected','Unreal started during resume'],reach
    assert not b.pauses_anvil('owner',recover=True) and not b.pauses_anvil('unreal',recover=True),'a controller that starts up paused pauses Anvil again'
    # the lab's pause carries its reason and the lab lifts it
    assert b.pause('Unreal detected') and why()=='Foundry lab: Unreal detected',why()
    assert b.resume_own() and not file.exists(),'the lab did not lift its own pause'
    # a pause someone else set stays when the lab resumes
    assert b._quiet('pause','an agent needs the memory for a bake') and b.resume_own() and why()=='an agent needs the memory for a bake',why()
    # the owner's Anvil buttons in the dashboard: continue lifts whatever it is; pause is named
    assert b.resume() and not file.exists()
    assert b.pause() and why().startswith('Foundry dashboard: the owner pressed pause'),why()
    assert b.resume_own() and file.exists(),"the lab's resume lifted the pause of the owner's Anvil button"
    assert b.resume() and not file.exists()
    log=[json.loads(l)['event'] for l in (t/'out/state/pause-log.jsonl').read_text().splitlines()]
    assert log==['pause','resume','pause','resume','pause','resume'],log
print('anvil pause from the lab: ok')
