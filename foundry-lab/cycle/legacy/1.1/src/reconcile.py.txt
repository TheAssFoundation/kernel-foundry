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
        if not selected:
            oldstage=current['result']['stage'] if current else 0
            expected={'native':3,'crc16':4,'crc7_be':5}.get(out['action'],oldstage)
            need((out['action']==cycle.STEPS[oldstage] or (out['action']=='edit' and oldstage))
                 and stage==expected and result['compiled']==kit.HELPERS[:stage] and
                 sorted(result['linked'])==sorted(result['compiled']),'Unexpected stage or helper set')
            if current:
                cycle.verified_images(current,rows)
                old=current['result']
                need(all(result[k]==old[k] for k in ('config','flags')) and
                     result['images']['reference']==old['images']['reference'] and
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
        # Count and history share one atomic status write. Recovery belongs to the
        # preceding batch and cannot earn this batch automatic qualification.
        added=not any(h['head']==row['hash'] for h in relay.d['history'])
        count=int(added and not recovered)
        fields=dict(last_outcome=out['status'],incident=out['summary'] if out['status']=='blocked' else '',
                    history=([rec]+[h for h in relay.d['history'] if h['head']!=row['hash']])[:6],
                    changes=relay.d.get('changes',0)+count*int(linked),count=relay.d['count']+count,
                    head=row['hash'],seq=row['seq'],actor='',stage=5)
        if recovered:
            fields.update(recovered_row=row['seq'],initial_build=cycle.selection(relay.lab),
                          message=f"Recovered verified result for ledger #{row['seq']} without replay.")
        else:
            fields.update(phase='verified',message='Ledger and journal verified. Build state saved.')
        relay.live_process=False
        relay.save(**fields)
        claim(row['prev'],rec['tag'],'recorded')


def commit(relay,rows,entry,rec,batch):
    row=rows[-1]
    need(entry['chain']==rec['chain'] and entry['n']==rec['event'],'Missing journal acknowledgement')
    _selection(relay,rows,row,rec,cycle.directory(rec['tag']),batch,False)


def _restore(relay,rows,row,link):
    from turns import ROOT,BUNDLE
    folder=cycle.directory(link['tag'])
    doc=ledger_receipt(ROOT,row)
    need(doc and doc['format']==cycle.FORMAT and doc['bundle']==BUNDLE,'Missing matching Cycle receipt')
    # Never trust a tag, filename, ACK or standalone outcome as a build receipt.
    run=doc['run']
    previous=rows[-2]
    actor=row['actor'].lower()
    need(run['id']==folder.name and folder.name.startswith(actor+'-'+row['prev'][:10]+'-')
         and doc['actor']==actor and doc['input_ledger']==row['prev']==previous['hash']
         and actor!=previous['actor'].lower(),'Turn identity mismatch')
    need(sha(kit.checked(folder/'receipt.json',131072))==row['artifacts'][0]['sha256'],
         'Local receipt differs from ledger')
    response=kit.read(folder/'response.json')
    for field in FIELDS:response[field]=response[field].strip()
    need(response==doc['result'] and response['case']==row['case'],'Original model result differs')
    out=kit.read(folder/'outcome.json')
    need(out==doc['cycle'] and out['action']==response['action'] and
         out['status'] in ('linked','blocked','held','reviewed') and
         row['state']==('BLOCKED' if out['status']=='blocked' else response['state'])
         and (out['status']!='linked' or row['state']=='REPORTED'),'Outcome mismatch')
    src=matching_event(relay.lab.book,previous,latest=False)
    need(src and src['chain']==run['input_event_chain'] and src['n']==doc['input_journal'],'Input journal differs')
    e=matching_event(relay.lab.book,row,min_n=src['n'])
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
    _selection(relay,rows,row,rec,folder,'recovered-'+row['hash'][:16],True)


def reconcile(relay,rows):
    """Use the predecessor claim, not the new head's unclaimed model slot."""
    from turns import read_claim, ROOT
    current=cycle.read_current()
    if current:cycle.validate(current,rows)
    # Retain a visible stop for an older unresolved transaction. Never choose
    # between multiple orphaned builds or rewind across a later manual note.
    for row in rows[(current['row'] if current else 0):]:
        if row.get('type')!='work' or row['actor'] not in ('Claude','Codex'):continue
        link=read_claim(row['prev'])
        if not link and row is not rows[-1]:continue
        doc=ledger_receipt(ROOT,row)
        if not doc or doc.get('format')!=cycle.FORMAT:
            need(link.get('phase')!='recording',f"Ledger #{row['seq']} differs from a pending claim. Inspect the receipt.")
            continue
        linked=doc.get('cycle',{}).get('status')=='linked'
        if not linked and link.get('phase')=='recorded':continue
        need(row is rows[-1],f"Unresolved earlier Cycle result at ledger #{row['seq']}. Reconcile the earlier record first.")
        need(link.get('phase') in ('recording','recorded'),f"Ledger #{row['seq']} has no matching claim. Verify before continuing.")
        break
    else:
        row=rows[-1]
        if not current or current['ledger']!=row['hash']:return
        link=read_claim(row['prev'])
        if link.get('phase')=='recorded' and any(h['head']==row['hash'] for h in relay.d['history']):return
    try:
        _restore(relay,rows,row,link)
    except Exception as exc:
        from turns import Halt
        if isinstance(exc,Halt):raise
        raise ValueError(f"Ledger #{row['seq']} recovery held. {exc}") from exc


def require_settled(rows):
    """Manual qualification cannot use the old selection during pending recovery."""
    from turns import ROOT, read_claim
    current=cycle.read_current()
    if current:
        cycle.validate(current,rows)
        selected=rows[current['row']-1]
        need(read_claim(selected['prev']).get('phase')=='recorded',
             f"Ledger #{selected['seq']} needs reconciliation before qualification.")
    for row in rows[(current['row'] if current else 0):]:
        if row.get('type')!='work':continue
        link=read_claim(row['prev'])
        if not link and row is not rows[-1]:continue
        doc=ledger_receipt(ROOT,row)
        need(link.get('phase')!='recording' and not (doc and doc.get('cycle',{}).get('status')=='linked'),
             f"Ledger #{row['seq']} needs reconciliation before qualification. Use Start turns to check it.")
