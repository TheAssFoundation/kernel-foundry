"""A public reproduction of an interrupted Cycle 1 save, with synthetic receipts."""
def run(lab,tmp,rejects):
    import cycle, turns, reconcile, forge_build as kit, host
    from turn_packet import pack,digest
    from unittest.mock import patch
    from pathlib import Path
    import shutil

    # offline.py creates this account. Never point this fixture at a real lab.
    assert Path.home()==tmp and tmp.name.startswith('cycle-offline-') and host.STORE.is_relative_to(tmp)
    assert not cycle.read_current() and not (turns.ROOT/'ledger.jsonl').exists()
    r=lab.relay
    prior=dict(seq=1,prev='0'*64,hash='a'*64,actor='Codex',note='Original fixture',state='REPORTED',case='BUILDER',type='work')
    row=dict(seq=2,hash='b'*64,actor='Claude',prev=prior['hash'],note='Native fixture',state='REPORTED',case='BUILDER',type='work')
    rows=[prior,row]
    for event in rows:
        text=f"KFT738 #{event['seq']} {event['hash']} | BUILDER REPORTED | HOLD\n{event['note']}"
        lab.book.event(event['actor'].lower(),'Note',text)
    first=reconcile.matching_event(lab.book,prior,latest=False)
    ack=turns.journal_match(lab.book,row)
    tag='claude-'+prior['hash'][:10]+'-'+'c'*10
    folder=cycle.directory(tag)
    (folder/'out').mkdir(parents=True)
    shutil.copytree(kit.PILOT,folder/'pilot')
    (folder/'build.log').write_text('Synthetic fixture')
    result=dict(stage=3,recipe=kit.version(),source=kit.PIN,compiled=kit.HELPERS[:3],
                linked=kit.HELPERS[:3],log=host.sha(folder/'build.log'))
    out=dict(status='linked',action='native',stage=3,inputs=kit.version(),edits={},previous='',result=result)
    model=dict(case='BUILDER',analysis='A fixture',state='REPORTED',finding='Fixture',
               challenge='Check',question='Next stage?',action='native')
    doc=dict(format=cycle.FORMAT,actor='claude',bundle=turns.BUNDLE,input_ledger=prior['hash'],
             input_journal=first['n'],verified_excerpts=[],cycle=out,result=model,
             run=dict(id=tag,input_event_chain=first['chain'],model='fixture'))
    raw=pack(doc).encode()
    h=digest(raw)
    for key,value in [('response',model),('outcome',out),('receipt',doc)]:
        (folder/(key+'.json')).write_text(pack(value))
    vault=turns.ROOT/'vault'
    vault.mkdir(parents=True,exist_ok=True)
    (vault/h).write_bytes(raw)
    row['artifacts']=[dict(sha256=h,path='vault/'+h,source='inbox/shared/claude/'+h+'/receipt.txt')]
    conflict=dict(saved=True,verified=True,journal=True,head=row['hash'],entries=2,event=ack['n'],
                  chain=ack['chain'],mirror='owner edits preserved',receipt_mirror='synced')
    assert reconcile.mirror_warning(conflict)
    (folder/'exchange.json').write_text(pack(conflict))
    turns.claim(prior['hash'],tag,'recording')
    rejects(lambda:reconcile.require_settled(rows))
    def guard(head):
        assert head==row['hash']
    with patch.object(r,'guard',guard),patch.object(reconcile,'unreal',lambda:[]),patch.object(
            kit,'verify_build',lambda root,stage:dict(stage=stage)):
        (folder/'outcome.json').write_text('{}')
        rejects(lambda:reconcile.reconcile(r,rows))
        assert not cycle.read_current()
        (folder/'outcome.json').write_text(pack(out))
        reconcile.reconcile(r,rows)
        current=cycle.read_current()
        assert current['ledger']==row['hash'] and cycle.STEPS[current['result']['stage']]=='crc16'
        assert (folder/'verified.json').is_file()
        reconcile.reconcile(r,rows)
        reconcile.require_settled(rows)
        assert current==cycle.read_current() and len(r.d['history'])==1
        assert r.d['count']==r.d['changes']==0 and not lab.book.jobs(True)
    print('PASS public recovery fixture, damaged outcome refused, original mirror conflict reconciled exactly once')
