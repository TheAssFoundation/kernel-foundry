"""Owner-initiated clean starts. The journal is the commit point, even after a crash."""
import os, re, secrets
from host import STORE, GUARD, unreal, atomic
from turn_packet import need, pack, clean_json
import cycle
from journal import now

LABEL='Three-helper reset'
QUESTION=('Start from the pinned int_pow, int_sqrt and num_digits sources. '
          'What does the native recipe verify for these three helpers? '
          'Rebuild the baseline before adding a CRC helper. No prior build or boot carries credit.')

def marker(book,rows=None):
    with book.lock:
        row=book.db.execute("""SELECT body,chain FROM events WHERE json_extract(body,'$.actor')='owner'
            AND json_extract(body,'$.label')=? ORDER BY n DESC LIMIT 1""",(LABEL,)).fetchone()
        if not row:return {}
        book.verify()
        d=clean_json(row[0])
        n=d['row']
        need(type(n)==int and n>0 and re.fullmatch('[0-9a-f]{24}',d['series']) and
             d['promotion']=='HOLD' and re.fullmatch('[0-9a-f]{64}',d['head']),'Invalid reset receipt')
        if rows is not None:
            need(n<=len(rows) and rows[n-1]['hash']==d['head'] and rows[n-1]['seq']==n,
                 'Clean start does not belong to this ledger.')
        return dict(d,chain=row[1])

def place(key,create=False):
    folder=cycle.ROOT/('series-'+key)
    need(folder.resolve()==folder,'Unexpected clean start directory')
    if create:
        folder.mkdir(mode=0o700)
        (folder/'claims').mkdir(mode=0o700)
    for p in (folder,folder/'claims'):
        need(p.resolve()==p and p.is_dir() and p.stat().st_uid==os.getuid() and
             p.stat().st_mode&0o077==0,'Missing or unsafe clean start directory')
    return folder

def bind(relay):
    import turns
    d=marker(relay.lab.book)
    relay.series=d
    if d:
        folder=place(d['series'])
        need(d['bundle']==relay.lab.bundle,'Reset belongs to a different lab bundle')
        turns.STATE=folder/'status.json'
        turns.CLAIMS=folder/'claims'
        cycle.CURRENT=folder/'current.json'
        cycle.FLOOR=d['row']
    else:
        turns.STATE=turns.DIR/'status.json'
        turns.CLAIMS=turns.DIR/'claims'
        cycle.CURRENT=cycle.ROOT/'current.json'
        cycle.FLOOR=0

def view(rows,d):
    """Keep 1-based row positions for verification. Expose only original inputs before the boundary."""
    if not d:return rows
    n=d['row']
    need(0<n<=len(rows) and rows[n-1]['hash']==d['head'],'Ledger differs from reset')
    old=[]
    for row in rows[:n]:
        inputs=[a for a in row['artifacts'] if row['seq']<=34 and a['source'] in (
                'records/diagnostic/coverage.json','records/comparison/source/misc.c','records/pin/lab/compare.c')]
        old.append(dict(seq=row['seq'],hash=row['hash'],prev=row['prev'],actor='Owner',type='baseline',
                        note='',state='OPEN',case='BASE',artifacts=inputs))
    return old+rows[n:]

def inspect_last(lab,q):
    if not q or q['state']!='failed':return ''
    from guest_recovery import serial_report
    try:
        job=lab.book.get(q['job'])
        need(job==cycle.kit.read(cycle.ROOT/'qualifications'/q['receipt']),'Job differs')
        attempt=job['attempts'][-1]
        need(attempt['build']==q['build'] and attempt['status']=='failed','Different build')
        report,_=serial_report(attempt)
        return q['build'][:12]+' · '+report['observation']
    except (OSError,KeyError,ValueError,TypeError,IndexError,RuntimeError):
        return 'Previous recording unavailable or inconsistent. No diagnosis.'

def reset(relay,args):
    """Only the ticket-authenticated owner control accepts this command. No model calls."""
    import turns
    lab=relay.lab
    need(type(args)==dict and set(args)=={'head','batch','ticket','build'},'Invalid reset request')
    # While paused the installer has verified track.py offline. Rehash every row here, too.
    frozen=lab.phase=='paused'
    rows=turns.read_rows() if frozen else turns.status_rows()
    with lab.lock:
        need(args==dict(head=turns.head(),batch=relay.d['batch'],ticket=relay.ticket(),
                        build=cycle.selection(lab)) and rows[-1]['hash']==args['head'],
             'Stale reset request. No changes.')
        need(not lab.busy and lab.quiet.is_set() and not lab.pending and not lab.book.jobs(True) and not lab.error
             and not relay.d['active'] and relay.quiet.is_set() and not relay.live_process
             and not any((STORE/'logs').glob('*.live')),'Wait for the job and turn queues to finish.')
        if frozen:
            need(lab.phase=='paused' and lab.stop.is_set() and GUARD.is_file() and
                 not lab.online and not lab.status()['mcp'],'Pause is incomplete')
        else:
            turns.check_lab(lab.status())
            need(not lab.stop.is_set() and not unreal(),'Pause or Unreal guard active')
        need(lab.bundle==turns.BUNDLE and lab.coverage['promotion']=='HOLD' and
             set(cycle.baseline(lab))==set(cycle.MATH),'Baseline mismatch')
        need(turns.journal_match(lab.book,rows[-1]),'No verified handoff at this ledger head')
        previous=marker(lab.book,rows)
        need(previous==relay.series,'Reset changed during verification')
        q=cycle.last_qualification()
        if (previous and previous['head']==args['head'] and not q and not cycle.read_current()
            and not turns.read_claim(args['head']) and relay.d['phase']=='off'):
            return
        need(turns.read_claim(args['head']).get('phase')!='recording','Resolve the pending ledger write first')
        report=inspect_last(lab,q)
        key=secrets.token_hex(12)
        folder=place(key,True)
        msg='Clean start · three original helpers. Next turn rebuilds the native baseline. Promotion held.'
        state=relay.defaults() | dict(batch=key[:16],message=msg,head=args['head'],seq=len(rows),since=now())
        atomic(folder/'status.json',pack(state)+'\n')
        for p in (folder,cycle.ROOT):
            fd=os.open(p,os.O_DIRECTORY)
            try:os.fsync(fd)
            finally:os.close(fd)
        need(turns.head()==args['head'],'Ledger moved. No reset committed.')
        lab.book.event('owner',LABEL,msg,series=key,head=args['head'],row=len(rows),bundle=lab.bundle,
                       previous_build=args['build'],last_job=q.get('job',''),diagnosis=report,promotion='HOLD')
        bind(relay)
        relay.d=state
        relay.issue=relay.permission=None
        relay.cancel.clear()
        relay.finish.clear()
        relay.preview={}
