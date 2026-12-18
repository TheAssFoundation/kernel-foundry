#!/usr/bin/env python3
"""Publish only the compact work index to the already installed local Lab journal."""
import sys,os,re
from pathlib import Path
import track as t
from lab import rpc,save,pretty
from check import need,BUNDLE,read,sha
def digest_text(r):
    last=t.latest(r)
    done=[k for k,v in last.items() if v['state']=='DONE']
    pending=[k for k,v in last.items() if v['state'] in ('FAILED','BLOCKED','RECHECK','REPORTED','RUNNING')]
    ids=[]
    for name in ('candidate','corrected'):
        key='KVM-'+name
        ji=t.safe(Path('local/jobs')/name/'id.txt')
        jid=ji.read_text().strip() if ji.is_file() else ''
        ids.append(name+' '+last.get(key,{}).get('state','OPEN')+(' '+jid if re.fullmatch('[a-f0-9]{12}',jid) else ''))
    boots=sum(k.startswith('BOOT-') for k in done)
    reviews=t.reviews(r)
    msg='\n'.join([
        'KFT738 | Shared ledger for Claude and Codex | '+('archived' if t.closed(r) else 'open')+' | promotion HOLD',
        'Lab working folder '+str(t.P),
        'README.md checklist | ledger.jsonl history | AGENTS.md | FILETREE.md | '+('completed/' if t.closed(r) else '')+t.HAND+' | records/ evidence | reviews/ | completed/',
        'Read README.md and ledger.jsonl in the lab folder if the testing root is shared. Direct job pages via lab.evidence. Documents is the owner copy.',
        'Snapshot '+t.anchor(r)+' | '+str(len(r))+' events',
        'Done '+str(len(done))+'/'+str(len(t.CASES))+' · '+', '.join(done),
        'Pending or blocked · '+(', '.join(pending) or 'see checklist'),
        'Direct KVM · '+' | '.join(ids)+' · accepted distro boots '+str(boots)+'/12',
        'At intake, 6 fresh QEMU TCG boots, 48 rounds, 128 places of pi. Prior research and GMP replays are separate. No distro credit. Three Rust helpers in diagnostic scope. Width contract, production identity, native flags and runtime require separate evidence.',
        'Full review · '+' | '.join(k+' '+reviews.get(k,{}).get('state','pending') for k in t.MODELS),
        'Claude, inspect the raw evidence independently. Check existing job IDs first. Avoid duplicate submissions. Record your own verdict after review.'])
    need(len(msg)<=1800,'Local note too long. Use the ledger packet.')
    return msg
def publish():
    with t.lock('.share.lock'):
        with t.lock():
            r=t.rows_checked()
            text=digest_text(r)
            receipt='local/posted/'+sha(text.encode())+'.json'
        status=rpc('status')
        need(status['bundle']==BUNDLE and status['phase']=='open' and not status['guard'] and not status['engine'] and status['mcp'],'Lab not ready. Files saved locally.')
        def find(s):
            return next((a for a in s['events'] if a.get('label')=='Note' and a.get('actor')=='codex' and a.get('text')==text),None)
        item=find(status)
        if item is None:
            x=rpc('note',{'actor':'codex','text':text})
            need(x.get('saved') is True and re.fullmatch('[0-9a-f]{64}',x['chain']),'Journal did not acknowledge the note.')
            item=find(rpc('status'))
            need(item and item['chain']==x['chain'],'Posted note was not observed. Check Run history.')
        save(receipt[:-5]+'-'+item['chain'][:12]+'.json',pretty(item))
        from mirror import sync
        with t.lock():sync()
        print('Shared progress note verified in lab.status ·',item['chain'][:12],flush=True)
def try_share():
    try:publish();return True
    except Exception as e:
        print('Local ledger retained. Shared note pending —',str(e)[:400],file=sys.stderr)
        return False
if __name__=='__main__':
    os.umask(0o077)
    sys.exit(0 if try_share() else 2)
