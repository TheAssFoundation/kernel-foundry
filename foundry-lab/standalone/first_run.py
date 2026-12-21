"""Exercise real reset and first packet in stage-test's private namespace only."""
import sys, threading, time
from pathlib import Path
assert __file__=='/test.py' and not Path('/dev/kvm').exists() and not (Path.home()/'.config/systemd/user').exists()
sys.path.insert(0,str(Path.cwd()))
import controller, cycle, turns, turn_worker, fresh
from unittest.mock import patch
lab=controller.Lab()
server=controller.http.server.ThreadingHTTPServer(('127.0.0.1',controller.PORT),controller.HTTP)
server.lab=lab
controller.background(server.serve_forever)
lab.start()
for _ in range(200):
    if lab.phase=='paused':lab.resume()
    if lab.ready():break
    time.sleep(.05)
assert lab.ready() and not lab.busy and not lab.book.jobs(True)
r=lab.relay
h=turns.head()
fresh.reset(r,dict(head=h,batch=r.d['batch'],ticket=r.ticket(),build=cycle.selection(lab)))
assert turns.STATE.exists() and not cycle.CURRENT.exists() and not turns.read_claim(h)
rows,entry=r.inputs(dict(head=h,start='current'))
class Reached(Exception):pass
def stub(actor,folder,prompt,caps,check,cancel,launch,models=None):
    assert prompt and folder.is_dir()
    check();raise Reached()
with patch.object(turn_worker,'agent_call',stub):
    try:r.step(rows,entry,'')
    except Reached:pass
    else:raise AssertionError('No first packet')
print('PASS fresh series created status, claims, run folder and first packet without a selected build',flush=True)
real=turn_worker.exchange
entered=threading.Event()
def slow(*a,**kw):
    entered.set();time.sleep(.25);return real(*a,**kw)
with patch.object(turn_worker,'exchange',slow):
    thread=controller.background(lab.verify_local);assert entered.wait(2)
    r.guard(h);thread.join(3);assert not thread.is_alive() and lab.ready()
print('PASS guard during slow periodic verification',flush=True)
with patch.object(turn_worker,'exchange',return_value={'verified':False}):
    try:lab.verify_local()
    except (RuntimeError,ValueError):pass
    else:raise AssertionError('Invalid ledger accepted')
    assert not lab.status()['ready']
lab.verify_local();assert lab.ready() and turns.head()==h
print('PASS invalid ledger blocked and real recheck recovered, unchanged head, zero model calls')
p=Path('/tmp/fixture.json')
for body,expected in [('bad json',False),('{"is_error":false,"result":"limit reset"}',False),('{"is_error":true,"result":"Fable limit reached, resets later"}',True)]:
    p.write_text(body);assert turn_worker.claude_limit(p)==expected
print('PASS provider limit classification')
