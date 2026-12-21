"""Finish an interrupted local selection. Never append, replay Exchange or run a client."""
import json
import os
from host import atomic, unreal, sha
from journal import stamp
from turn_packet import need, pack, ledger_receipt, FIELDS
import cycle
import forge_build as kit


def matching_event(book, row, latest=True, min_n=0):
    from turns import LEGACY, matches
    # Verification walks the whole chain. Filter only note events in SQL, without
    # materializing an unbounded list of unrelated boot and controller messages.
    with book.lock:
        book.verify()
        text = f"KFT738 #{row['seq']} {row['hash']} | {row['case']} {row['state']} | HOLD\n{row['note']}"
        sql = """SELECT n, body, chain FROM events
                 WHERE json_extract(body,'$.label')='Note'
                 AND json_extract(body,'$.actor')=?
                 AND (json_extract(body,'$.text')=? OR chain=?)"""
        hit = []
        for n, b, h in book.db.execute(sql, (row['actor'].lower(), text, LEGACY[1])):
            e = dict(json.loads(b), n=n, chain=h)
            if matches(row,e):
                need(not hit, 'Duplicate journal links. Inspect the handoff.')
                hit.append(e)
        if not hit:
            return None
        e=hit[0]
        need(e['n']>min_n,'A stale journal entry cannot trigger a turn.')
        if latest:
            newer=book.db.execute("""SELECT 1 FROM events WHERE n>?
                       AND json_extract(body,'$.label')='Note'
                       AND json_extract(body,'$.actor') IN ('claude','codex') LIMIT 1""",(e['n'],)).fetchone()
            need(not newer,'A newer agent note needs review. Wait for the next linked handoff.')
        return e


def mirror_warning(ack):
    copies=[ack.get('mirror'),ack.get('receipt_mirror'),ack.get('adapter_mirror','synced'),
            *ack.get('evidence_mirror',{}).values()]
    return any(c!='synced' for c in copies)


def _selection(relay, rows, row, rec, folder, batch, recovered):
    """Publication is idempotent across process death on either side of the rename."""
    from turns import claim
    out=rec['cycle']
    linked=out['status']=='linked'
    current=cycle.read_current()
    selected=bool(current and current['ledger']==row['hash'])
    if selected:
        need(linked and current['tag']==rec['tag'], 'Selected build conflicts with this receipt')
        cycle.validate(current, rows)
    else:
        need(out['previous']==(current['id'] if current else ''),'Prior build differs. Do not replace it.')
    if recovered and out.get('check',{}).get('check')=='serial':
        import run_control
        need(run_control.serial(out['check'])==out['observation'],'Recovered serial review changed')
    if recovered and linked:
        # The build has been out of the controller's custody. Re-read the raw evidence.
        result=out['result']
        stage=out['stage']
        need(result['stage']==stage and result['recipe']==kit.version() and result['source']==kit.PIN,
             'Recipe, source or stage changed')
        need(out['inputs']==kit.hashval(kit.pilot_hashes(folder/'pilot')),'Staged inputs changed')
        need(sha(kit.checked(folder/'build.log'))==result['log'],'Build log changed')
        proof=kit.verify_build(folder/'out',stage)
        need(all(result.get(k)==v for k,v in proof.items()),'Rechecked build differs from the ledger')
        if stage>5:
            import expansion
            need(out['action']=='convert' and stage in (6,7) and out['target']==expansion.TARGETS[stage-6] and
                 expansion.census(folder/'out',result)==result['inventory'],'Invalid extended conversion')
        if 'receipts_sha256' in result:
            cycle.turn_evidence.summary(folder/'out',result)
        if not selected:
            oldstage=current['result']['stage'] if current else 0
            expected={'native':3,'crc16':4,'crc7_be':5,'convert':oldstage+1}.get(out['action'],oldstage)
            need((out['action']==cycle.STEPS[oldstage] or (out['action']=='convert' and oldstage in (5,6) and out['conversion']==expansion.queue(current,rows[:row['seq']-1])['eligible'][0]) or (out['action']=='edit' and oldstage))
                 and stage==expected and result['compiled']==kit.HELPERS[:stage] and
                 sorted(result['linked'])==sorted(result['compiled']),'Unexpected stage or helper set')
            if current:
                cycle.verified_images(current,rows)
                old=current['result']
                need(all(result[k]==old[k] for k in ('config','flags')) and
                     (result['images']['reference']==old['images']['reference'] or (stage==6 and result['probe']!=old['probe'])) and
                     result['images']['corrected']!=old['images']['corrected'] and
                     result['code']!=old['code'],'Reference or executable proof mismatch')
    with relay.lock:
        relay.guard(row['hash'])
        need(not unreal(),'Unreal is active. Finish recovery on the next Start.')
        need(cycle.read_current()==current,'Build selection changed during verification')
        # Check the exact link again under the journal writer lock.
        e=matching_event(relay.lab.book,row)
        need(e and (e['n'],e['chain'])==(rec['event'],rec['chain']),'Journal moved during verification')
        dst=folder/'verified.json'
        if os.path.lexists(dst):
            prior=kit.read(dst)
            need({k:v for k,v in prior.items() if k!='at'}=={k:v for k,v in rec.items() if k!='at'},
                 'Earlier verified record differs')
            rec=prior
        else:
            atomic(dst,pack(rec)+'\n')
        if linked and not selected:
            cycle.publish(out,rec,batch)
        # Recover credit only within the same explicitly resumed batch.
        added=not any(h['head']==row['hash'] for h in relay.d['history'])
        verified=list(relay.d.get('verified',[]))
        key=out.get('check',{}).get('id',row['hash'])
        same_batch=batch==relay.d['batch']
        count=int(added and same_batch and out['status'] in ('linked','reviewed') and all(v['id']!=key for v in verified))
        if not recovered and out['status'] in ('linked','reviewed'):need(count,'Duplicate result. No further call.')
        if count:
            verified.append(dict(id=key,head=row['hash'],seq=row['seq'],tag=rec['tag'],actor=rec['actor'],status=out['status'],at=rec['at'],requested=rec.get('requested','legacy'),reported=rec['model'],
                                 previous=out['previous'] or relay.lab.bundle,build=cycle.selection(relay.lab),summary=out['summary']))
        incident=''
        if out['status']=='blocked':
            hint=cycle.build_hint(out.get('failure_kind'),out['action'])
            incident=f"{hint} · {out['summary']} · turns/runs/{rec['tag']}/build.log"
        fields=dict(verified=verified,last_outcome=out['status'],incident=incident,
                    history=([rec]+[h for h in relay.d['history'] if h['head']!=row['hash']])[:6],
                    changes=relay.d.get('changes',0)+count*int(linked),count=relay.d['count']+count,
                    head=row['hash'],seq=row['seq'],actor='',stage=5)
        if recovered:
            fields.update(recovered_row=row['seq'],initial_build=relay.d['initial_build'] if same_batch else cycle.selection(relay.lab),
                          message=f"Recovered verified result for ledger #{row['seq']} without replay.")
        else:
            fields.update(phase='verified',message='Ledger and journal verified. Build state saved.')
        relay.live_process=False
        relay.save(**fields)
        claim(row['prev'],rec['tag'],'recorded',rec.get('provider','alternate'))


def commit(relay,rows,entry,rec,batch):
    row=rows[-1]
    need(entry['chain']==rec['chain'] and entry['n']==rec['event'],'Missing journal acknowledgement')
    _selection(relay,rows,row,rec,cycle.directory(rec['tag']),batch,False)


def _proof(book,rows,row,link):
    """Verify the exact receipt and both journal links, without changing selection."""
    from turns import ROOT,BUNDLE,next_actor
    folder=cycle.directory(link['tag'])
    doc=ledger_receipt(ROOT,row,('foundry-turn-1',cycle.FORMAT))
    need(doc and doc['bundle']==BUNDLE and row['seq']>=2,'Missing matching turn receipt')
    # Never trust a tag, filename, ACK or standalone outcome as a build receipt.
    run=doc['run']
    if row['actor'].lower()=='codex':
        import turn_worker
        turn_worker.verify_codex(folder,run)
    import fresh
    d=fresh.marker(book,rows)
    if d and row['seq']>d['row']:
        need(run.get('reset_chain')==d['chain'],'Turn belongs to a different series')
    previous=rows[row['seq']-2]
    actor=row['actor'].lower()
    # Old receipts always alternated. A repeat author requires matching explicit
    # routing in both the owner controller's claim and the ledger-bound receipt.
    provider=run.get('provider','alternate')
    need(run['id']==folder.name and folder.name.startswith(actor+'-'+row['prev'][:10]+'-')
         and doc['actor']==actor and doc['input_ledger']==row['prev']==previous['hash']
         and link.get('provider','alternate')==provider
         and actor==next_actor(provider,previous['actor'].lower()),'Turn identity mismatch')
    need(sha(kit.checked(folder/'receipt.json',131072))==row['artifacts'][0]['sha256'],
         'Local receipt differs from ledger')
    response=kit.read(folder/'response.json')
    for field in FIELDS:response[field]=response[field].strip()
    need(response==doc['result'] and response['case']==row['case'],'Original model result differs')
    out=None
    if doc['format']==cycle.FORMAT:
        out=kit.read(folder/'outcome.json')
        need(out==doc['cycle'] and out['action']==response['action'] and
             out['status'] in ('linked','blocked','held','reviewed') and
             row['state']==('BLOCKED' if out['status']=='blocked' else response['state'])
             and (out['status']!='linked' or row['state']=='REPORTED'),'Outcome mismatch')
    else:
        need(response['state']==row['state'] and 'cycle' not in doc and
             not os.path.lexists(folder/'outcome.json'),'Unexpected legacy build')
    src=matching_event(book,previous,latest=False)
    need(src and src['chain']==run['input_event_chain'] and src['n']==doc['input_journal'],'Input journal differs')
    e=matching_event(book,row,latest=row is rows[-1],min_n=src['n'])
    need(e,'Missing journal note. Repair the journal link before starting. Do not repeat the record.')
    ackfile=folder/'exchange.json'
    if os.path.lexists(ackfile):
        ack=kit.read(ackfile)
        need(ack.get('saved') is True and ack.get('verified') is True and
             (ack.get('head'),ack.get('entries'))==(row['hash'],row['seq']),'Conflicting Exchange response')
        if ack.get('journal') is True:
            need((ack.get('event'),ack.get('chain'))==(e['n'],e['chain']),'Journal acknowledgement differs')
    rec=dict(tag=folder.name,cycle=out,at=stamp(),actor=actor,model=run['model'],seq=row['seq'],
             event=e['n'],chain=e['chain'],head=row['hash'],case=row['case'],state=row['state'],
             text=row['note'],sources=doc['verified_excerpts'],analysis=response['analysis'],
             receipt=row['artifacts'][0]['source'])
    if 'provider' in run:rec['provider']=provider
    if 'requested' in run:rec['requested']=run['requested']
    return rec


# Old and new pilots cannot share a selected image. Explicit retirement preserves
# the old selection and its evidence. It confers no build or qualification credit.
OLD_RECIPE='dfe09e9ef2c7b42374fb0d1a534904c9134fdfc91a6357ffc6223ff6c617df34'
RECIPE_12='e46ec48ccc39b5c18cd8c27423d5214c76e06bf8388d58e6d9e5116208f10070'
# The 1.3.1 and 1.3.2 dashboard updates retained the 1.3 pilot.
RECIPE_13='9b5144f7a3200f4edd4ae019f34d0209043ce691428b1ae2e1cae570f7d29db7'
# 1.3.3 through 1.5 used one pilot, without the independent object reader.
RECIPE_133='a1ee678f40ac7a28e02fbfb27c87c5f32138be96fd21f6ff7331708fb8e7f8f9'
OLD_RECIPES=(OLD_RECIPE,RECIPE_12,RECIPE_13,RECIPE_133)
LABEL='Cycle result set aside'

class Pending(ValueError):
    def __init__(self,row,action):
        self.issue=dict(action=action,row=row['seq'],record=row['hash'])
        super().__init__(f"Ledger #{row['seq']} has an unselected or older pilot result. "
                         "Inspect its receipt. Set it aside to preserve it without build credit.")

def decisions(book,rows):
    skipped=set()
    if book is None:return skipped,0
    import fresh
    retired=fresh.marker(book,rows).get('row',0)
    with book.lock:
        book.verify()
        for (raw,) in book.db.execute("""SELECT body FROM events WHERE json_extract(body,'$.actor')='owner'
                                       AND json_extract(body,'$.label')=?""",(LABEL,)):
            d=json.loads(raw)
            row=rows[d['row']-1]
            need(d['row']==row['seq'] and d['record']==row['hash'] and d['receipt']==row['artifacts'][0]['sha256']
                 and d['action'] in ('retire','supersede'),'Owner disposition differs from ledger')
            skipped.add(row['hash'])
            if d['action']=='retire':retired=max(retired,row['seq'])
        import checkpoints
        for (raw,) in book.db.execute("SELECT body FROM events WHERE json_extract(body,'$.actor')='lab' AND json_extract(body,'$.label')=?",(checkpoints.LABEL,)):
            v=json.loads(raw)['rollback']
            if v['series']!=cycle.series_id():continue
            job=book.get(v['job']);need(job['state']=='failed' and job['checkpoint']['build']==v['failed'] and job['head']==v['head'],'Quarantine mismatch')
            need(set(v['links'])<={r['hash'] for r in rows},'Quarantine outside ledger')
            skipped.update(v['links'])
    return skipped,retired

def set_aside(relay,rows,issue):
    """Owner-only, under controller lock. Never replay an append or adopt stale code."""
    from turns import read_claim
    row=rows[issue['row']-1]
    need(row['hash']==issue['record'],'Selected row changed')
    link=read_claim(row['prev'])
    need(link.get('phase') in ('recording','recorded'),'Missing or conflicting claim')
    book=relay.lab.book
    current=cycle.read_current()
    archive=issue['action']=='retire'
    rec=_proof(book,rows,row,link)
    out=rec['cycle']
    need(out and out['status']=='linked','Only a linked result can be set aside')
    folder=cycle.directory(rec['tag'])
    need(out['inputs']==kit.hashval(kit.pilot_hashes(folder/'pilot')) and
         sha(kit.checked(folder/'build.log'))==out['result']['log'],'Staged inputs or log changed')
    if archive:
        need(current and current['ledger']==row['hash'] and current['result']['recipe'] in OLD_RECIPES,
             'Selection changed')
        cycle.validate(current,rows,archival=True)
        dest=cycle.ROOT/('retired-'+current['id']+'.json')
        need(not os.path.lexists(dest),'Archive already exists. Inspect the preserved selection.')
    else:
        need(row['seq']>(current['row'] if current else 0) and
             (row is not rows[-1] or out['result']['recipe'] in OLD_RECIPES),
             'This result needs normal recovery')
    skipped,_=decisions(book,rows)
    need(row['hash'] not in skipped or archive,'Already set aside')
    if row['hash'] not in skipped:
        book.event('owner',LABEL,f"Ledger #{row['seq']} preserved without credit. HOLD.",
                   **issue,receipt=row['artifacts'][0]['sha256'],run=rec['tag'])
    if archive:
        # If interrupted after the event, retrying only completes the rename.
        os.replace(cycle.CURRENT,dest)
        fd=os.open(cycle.CURRENT.parent,os.O_DIRECTORY)
        try:
            os.fsync(fd)
            if cycle.ROOT!=cycle.CURRENT.parent:
                target=os.open(cycle.ROOT,os.O_DIRECTORY)
                try:os.fsync(target)
                finally:os.close(target)
        finally:os.close(fd)

def reconcile(relay,rows):
    """Recover only against a verified ledger, never by row number alone."""
    from turns import read_claim, ROOT, claim
    current=cycle.read_current()
    if current:
        if current['result']['recipe'] in OLD_RECIPES:
            cycle.validate(current,rows,archival=True)
            raise Pending(rows[current['row']-1],'retire')
        cycle.validate(current,rows)
    book=relay.lab.book
    skipped,retired=decisions(book,rows)
    for row in rows[max(retired,current['row'] if current else 0):]:
        if row.get('type')!='work' or row['actor'] not in ('Claude','Codex') or row['hash'] in skipped:continue
        link=read_claim(row['prev'])
        doc=ledger_receipt(ROOT,row,('foundry-turn-1',cycle.FORMAT))
        if not doc or doc['format']!=cycle.FORMAT:
            if link.get('phase')=='recording':
                need(doc,f"Ledger #{row['seq']} differs from a pending claim. Inspect the receipt.")
                _proof(book,rows,row,link)
                with relay.lock:
                    relay.guard(rows[-1]['hash'])
                    need(read_claim(row['prev'])==link,'Claim changed during recovery')
                    claim(row['prev'],link['tag'],'recorded',link.get('provider','alternate'))
            continue
        out=doc['cycle']
        linked=out['status']=='linked'
        if not linked and link.get('phase')=='recorded':continue
        need(link.get('phase') in ('recording','recorded'),f"Ledger #{row['seq']} has no matching claim. Verify before continuing.")
        if linked and (row is not rows[-1] or out['result']['recipe'] in OLD_RECIPES):
            _proof(book,rows,row,link)
            raise Pending(row,'supersede')
        if row is not rows[-1]:
            _proof(book,rows,row,link)
            with relay.lock:
                relay.guard(rows[-1]['hash'])
                need(read_claim(row['prev'])==link,'Claim changed during recovery')
                claim(row['prev'],link['tag'],'recorded',link.get('provider','alternate'))
            continue
        break
    else:
        row=rows[-1]
        if not current or current['ledger']!=row['hash']:return
        link=read_claim(row['prev'])
        if link.get('phase')=='recorded' and any(h['head']==row['hash'] for h in relay.d['history']):return
    try:
        rec=_proof(book,rows,row,link)
        need(rec['cycle'],'Missing Cycle outcome')
        run=ledger_receipt(ROOT,row)['run']
        same=run.get('batch')==relay.d['batch'] and run.get('series')==cycle.series_id()
        batch=relay.d['batch'] if same else 'recovered-'+row['hash'][:16]
        _selection(relay,rows,row,rec,cycle.directory(rec['tag']),batch,True)
    except Exception as exc:
        from turns import Halt
        if isinstance(exc,Halt):raise
        raise ValueError(f"Ledger #{row['seq']} recovery held. {exc}") from exc


def require_settled(rows,book=None):
    """Manual qualification cannot use the old selection during pending recovery."""
    from turns import ROOT, read_claim
    current=cycle.read_current()
    if current:
        cycle.validate(current,rows)
        selected=rows[current['row']-1]
        need(read_claim(selected['prev']).get('phase')=='recorded',
             f"Ledger #{selected['seq']} needs reconciliation before qualification.")
    skipped,retired=decisions(book,rows)
    for row in rows[max(retired,current['row'] if current else 0):]:
        if row.get('type')!='work' or row['hash'] in skipped:continue
        link=read_claim(row['prev'])
        doc=ledger_receipt(ROOT,row)
        need(link.get('phase')!='recording' and not (doc and doc.get('cycle',{}).get('status')=='linked'),
             f"Ledger #{row['seq']} needs reconciliation before qualification. Use Start turns to check it.")
