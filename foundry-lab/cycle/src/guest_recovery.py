"""Keep failed checks in history, never as permanent work at the head of the queue."""
import hashlib
import re
from host import STORE, GUARD, encode, unreal
from journal import now
import runner
import forge_build as kit
from turn_packet import need

MISSING = 'Pi EULER expected once, got 0'


def serial_report(attempt):
    """Inspect a pinned copy locally. A report is never a substitute for runner.validate."""
    tag = attempt['tag']
    need(re.fullmatch('[0-9a-f]{24}', tag), 'Unexpected boot tag')
    raw = kit.checked(STORE/'logs'/(tag+'.log'), 4*1024*1024+32768).read_bytes()
    need(hashlib.sha256(raw).hexdigest() == attempt['sha256'], 'Failed serial digest changed')
    text = raw.decode(errors='replace').replace('\r', '')
    patterns = {
        'begin': r'^KF BEGIN tag='+tag+r' pid=1 ',
        'marker': r'KF6_EULER ',
        'value': r'KF6_EULER [^\n]*?value=\d+',
        'done': r'^KF6_EULER_DONE$',
        'child': r'^KF CHILD /euler code=0 signal=0$',
        'rounds': r'^KF ROUND tag='+tag+r' ',
        'summary': r'^KF SUMMARY tag='+tag+r' status=0 errors=0 warnings=0$',
        'restart': r'^KF RESTART tag='+tag+r'$',
        'reset': r'reboot: Restarting system',
    }
    hits = {key: len(re.findall(pattern, text, re.M)) for key,pattern in patterns.items()}
    if not hits['begin']:
        where = 'No matching PID 1 start in the recording'
    elif hits['value']:
        where = 'Euler value present'
    elif hits['marker']:
        where = 'Incomplete Euler line'
    elif hits['child']:
        where = 'Euler exited successfully but its value was absent'
    else:
        where = 'No Euler value or successful child exit after PID 1 started'
    report = dict(hits=hits, observation=where, bytes=len(raw), serial_sha256=attempt['sha256'],
                  diagnostics=len(runner.diagnostics(text)))
    # Never accept an incomplete recording. Only decide whether one fresh boot is useful.
    replay = (attempt.get('reason') == MISSING and attempt.get('exit') == 0 and
              not attempt.get('forced_stop') and not report['diagnostics'] and not hits['value'] and
              hits['begin']==1 and not re.search(r'KF6_EULER [^\n]*?value=\S+',text) and
              'KF PAUSED' not in text and not re.search(r'^KF CHILD (?!/euler code=0 signal=0$)', text, re.M)
              and all(v <= 1 for k,v in hits.items() if k != 'rounds'))
    return report, replay


def recover(lab, job):
    """Called under the journal lock, including for blocks left behind by an older release."""
    import cycle
    if (lab.phase != 'open' or lab.stop.is_set() or GUARD.exists() or lab.pending or lab.busy
        or not lab.relay.quiet.is_set() or unreal() or now()-lab.heartbeat > 6):
        return
    need(job['state']=='blocked' and job==lab.book.get(job['id']), 'Guest queue changed')
    need(job['bundle']==lab.bundle, 'Guest bundle changed. Check the lab installation.')
    # Evidence is append-only. Bind any automatic state transition to the last saved job.
    record=lab.book.db.execute("""SELECT json_extract(body,'$.snapshot') FROM events
        WHERE json_extract(body,'$.job')=? ORDER BY n DESC LIMIT 1""",(job['id'],)).fetchone()
    need(record and record[0]==hashlib.sha256(encode(job).encode()).hexdigest(), 'Blocked job snapshot mismatch')
    idx=len(job['done'])
    attempt=job['attempts'][-1]
    need(attempt['status']=='failed' and attempt['step']==idx+1 and
         attempt['slot']==job['plan'][idx] and attempt['reason']==job['detail'], 'Invalid failed attempt')
    report,replay=({},False)
    if attempt.get('sha256'):
        report,replay=serial_report(attempt)
    qualification=job['kind']=='qualification'
    if qualification and replay:
        spec=job['qualification']
        arm=attempt['slot']['arm']
        replay=(attempt['slot']['layer']=='kvm' and attempt.get('build')==spec['build']==cycle.selection(lab)
                and attempt.get('kernel')==spec['images'][arm] and attempt.get('config')==spec['config'])
    # One additional boot per job, including across a restart or a manual retry. No model call.
    replay=(qualification and replay and not job.get('replay_of') and
            sum(a.get('status')=='failed' for a in job['attempts'])==1)
    if replay:
        job.update(state='queued', replay_of=attempt['tag'],
                   detail='Missing Euler value. Repeating boot '+str(idx+1)+' once. No failed boot credited.')
        label='Qualification retry queued'
    else:
        job.update(state='failed')
        label='Check saved without credit'
    if report:
        job['failed_serial']=report
    lab.book.event('lab',label,job['detail'],job,tag=attempt['tag'],diagnosis=report)
    if qualification:
        cycle.snapshot(lab,job)
