#!/usr/bin/python3
"""Fake responses without external requests."""
import os,sys,json,time,pathlib
p=pathlib.Path
home=p.home()
actor=p(sys.argv[0]).name
if '--help' in sys.argv:
    print('--ignore-user-config --output-last-message --ephemeral --output-schema --skip-git-repo-check --sandbox --restricted --strict-mcp-config --no-session-persistence --permission-mode --output-format --tools')
    quit()
assert not any('API_KEY' in k for k in os.environ)
if actor=='codex':
    assert sys.argv[-1]=='-' and 'read-only' in sys.argv and '--ignore-user-config' in sys.argv and 'features.shell_tool=false' in sys.argv
else:
    assert sys.argv[sys.argv.index('--tools')+1]=='' and '--restricted' in sys.argv and '--strict-mcp-config' in sys.argv
data=json.loads(sys.stdin.read().split('\n')[-1])
with (home/'calls').open('a') as f:f.write(actor+' '+data['ledger']+'\n')
mode=(home/'mode').read_text().strip()
if mode=='hang':time.sleep(120)
if mode=='slow':time.sleep(1.8)
if mode=='bad':sys.exit(7)
n=str(data['row'])
k,f=next((k,f) for k,f in data['files'].items() if not f['context_only'])
quote=next(l[:55] for l in f['excerpts'][0]['text'].split('\n') if len(l.strip())>14)
r=dict(case='IDENTITY',state='REPORTED',finding='Synthetic check for test case '+n+' in an offline copy.',challenge='Fixture checks the ledger exchange.',analysis='The fixture uses a deterministic, simulated response. It contributes zero research evidence, no real lab data was changed.',question='Can you check the original relocation bytes for sample '+n+'?',sources=[dict(id=k,quote=quote)])
if mode=='quote':r['sources'][0]['quote']='this is a fabricated quote'
if mode=='stop':r['state']='BLOCKED'
if mode=='promote':r['state']='DONE'
if actor=='codex':
    p(sys.argv[sys.argv.index('--output-last-message')+1]).write_text(json.dumps(r))
else:
    print(json.dumps(dict(type='result',subtype='success',is_error=False,result=json.dumps(r),modelUsage={'fixture':{}})))
