"""Keep failed checks in history, never as permanent work at the head of the queue."""
import hashlib
import re
from host import STORE, GUARD, encode, unreal
from journal import now
import runner
import forge_build as kit
from turn_packet import need

MISSING = 'Pi EULER expected once, got 0'
NO_BOOT = 'Boot expected once, got 0'


def start_report(text,tag,slot):
    # Classify the bytes for the owner. This never produces a substitute recording.
    hits=text.count('KF BEGIN')
    if not hits:
        if re.search(r'(?m)(?:pid=\d+ release=|^KF BEG|^BEGIN tag=)',text):
            return 'fragment','Partial startup record. Cannot establish the boot identity'
        return 'absent','No startup marker recorded'
    if hits!=1:
        return 'duplicate','Multiple startup markers'
    start=text.index('KF BEGIN')
    line=text[start:].partition('\n')[0]
    found=re.fullmatch(r'KF BEGIN tag=(\S+) pid=(\S+) release=(\S+) cpus=(\S+) usable=(\d{1,20})',line)
    if not found:
        # Only identify a split provable from exactly one timestamped init announcement.
        init=r'\[\s*\d+\.\d+\] Run /init as init process\n'
        frame=text[start:start+300]
        left=frame.partition('\n')[0]
        message=re.search(init,frame)
        if message and message.start()<len(left):
            joined=re.sub(init,'',frame,count=1).partition('\n')[0]
            if len(re.findall(init,frame))==1 and start_report(joined,tag,slot)[0]=='exact':
                return 'split','Kernel init message interrupted the PID 1 line'
        return 'malformed','Startup marker present but incomplete or malformed'
    for label,observed,expected in zip(('tag','PID','release','CPU count'),found.groups(),
                                       (tag,'1','7.3.8-kf-pair',str(slot['cores']))):
        if observed!=expected:return 'mismatch','Startup '+label+' differs from the requested guest'
    if int(found[5]) <= 1048576*(64+slot['cores']*slot['mb']):
        return 'memory','Startup reports insufficient guest memory'
    if start and text[start-1]!='\n':
        return 'embedded','Startup line joined to other console output'
    return 'exact','Matching PID 1 start recorded'


def missing_start_only(text,attempt,kind):
    # Admission for ONE more attempt only. Do not generate a missing line, simulate
    # a pass, or retry conflicting identities, warnings or incomplete shutdowns.
    if kind not in ('split','embedded','absent') or attempt.get('reason')!=NO_BOOT:return False
    tag,slot=attempt['tag'],attempt['slot']
    if slot.get('layer')!='kvm' or not attempt.get('limits'):return False
    try:runner.validate(text,slot,tag,attempt['limits'])
    except runner.Fault as exc:
        if str(exc)!=NO_BOOT:return False
    except (ValueError,RuntimeError):return False
    else:return False
    child='KF CHILD /euler code=0 signal=0'
    parts=[child]
    cores=slot['cores']
    for n in range(1,slot['rounds']+1):
        parts.append(f"KF ROUND tag={tag} round={n} of={slot['rounds']} workers={cores} mib={slot['mb']*cores} atomic={32768*cores}")
    parts.extend(('KF TAINT value=0',f'KF SUMMARY tag={tag} status=0 errors=0 warnings=0',f'KF RESTART tag={tag}'))
    observed=[x for x in text.splitlines() if x.startswith(('KF CHILD','KF ROUND','KF TAINT','KF SUMMARY','KF RESTART'))]
    return (parts==observed and text.count('reboot: Restarting system')==1 and
            text.index(parts[-1]) < text.index('reboot: Restarting system') and
            (kind=='absent' or text.index('FOUNDRY: ')<text.index('KF BEGIN')<text.index(child)) and
            all(x==tag for x in re.findall(r'\btag=(\S+)',text if kind!='split' else
                re.sub(r'\[\s*\d+\.\d+\] Run /init as init process\n','',text))) and
            not re.search('KF PAUSED|KF ERROR|KF KMSG',text))



def serial_report(attempt):
    """Inspect a pinned copy locally. A report is never a substitute for runner.validate."""
    tag = attempt['tag']
    need(re.fullmatch('[0-9a-f]{24}', tag), 'Unexpected boot tag')
    raw = kit.checked(STORE/'logs'/(tag+'.log'), 4*1024*1024+32768).read_bytes()
    need(hashlib.sha256(raw).hexdigest() == attempt['sha256'], 'Failed serial digest changed')
    # Use the exact newline handling applied by runner.execute's read_text().
    text = raw.decode(errors='replace').replace('\r\n','\n').replace('\r','\n')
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
        'crc': r'KF CRC16=',
        'crc_ok': r'KF CRC16=65536 CRC7_BE=65536 CHECK=bb3d,ea PASS$',
    }
    hits = {key: len(re.findall(pattern, text, re.M)) for key,pattern in patterns.items()}
    kind,where=start_report(text,tag,attempt['slot'])
    if attempt.get('reason')==NO_BOOT:
        if hits['done']==hits['child']==1:where+='. Euler completed and exited successfully'
    elif kind=='exact':
        if hits['value']:where='Euler value present'
        elif hits['marker']:where='Incomplete Euler line'
        elif hits['child']:where='Euler exited successfully but its value was absent'
        else:where='No Euler value or successful child exit after PID 1 started'
    report = dict(hits=hits, startup=kind, observation=where, bytes=len(raw), serial_sha256=attempt['sha256'],
                  diagnostics=len(runner.diagnostics(text)))
    from boot_diagnostics import inspect_serial
    report['capture']=inspect_serial(text,tag,attempt['slot'])
    report['conflicts']=bool('KF PAUSED' in text or re.search(r'^KF CHILD (?!/euler code=0 signal=0$)',text,re.M)
                             or re.search(r'KF6_EULER [^\n]*?value=\S+',text) and not hits['value']
                             or any(v>1 for k,v in hits.items() if k!='rounds'))
    # Never accept an incomplete recording. Only decide whether one fresh boot is useful.
    replay = (kind=='exact' and attempt.get('reason') == MISSING and attempt.get('exit') == 0 and
              not attempt.get('forced_stop') and not report['diagnostics'] and not hits['value'] and
              hits['begin']==1 and not re.search(r'KF6_EULER [^\n]*?value=\S+',text) and
              'KF PAUSED' not in text and not re.search(r'^KF CHILD (?!/euler code=0 signal=0$)', text, re.M)
              and all(v <= 1 for k,v in hits.items() if k != 'rounds'))
    if (not replay and attempt.get('exit')==0 and attempt.get('forced_stop') is False
        and not report['diagnostics'] and hits['done']==hits['value']==hits['child']==1):
        replay=missing_start_only(text,attempt,kind)
    # Only an isolated pre-work PIT calibration failure can be discarded.
    pit=r'KF KMSG 4,\d+,\d+,-;tsc: Unable to calibrate against PIT'
    report['pit_only']=bool(kind=='exact' and report['diagnostics']==1 and re.fullmatch(pit,attempt.get('reason',''))
        and runner.diagnostics(text)==[attempt['reason']] and not report['conflicts']
        and hits['restart']==hits['reset']==1 and text.count('KF SUMMARY ')==1 and not hits['rounds'] and not hits['child']
        and f'KF SUMMARY tag={tag} status=1 errors=0 warnings=1' in text)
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
    idx=len(job['done'])+len(job.get('skipped',[]))
    attempt=job['attempts'][-1]
    need(attempt['status']=='failed' and attempt['step']==idx+1 and
         attempt['slot']==job['plan'][idx] and attempt['reason']==job['detail'], 'Invalid failed attempt')
    report,replay=({},False)
    if attempt.get('sha256'):
        report,replay=serial_report(attempt)
    qualification=job['kind']=='qualification'
    if qualification and job.get('retry_policy')=='per-slot-v1':
        return recover_slot(lab,job,attempt,report,replay)
    if qualification and replay:
        spec=job['qualification']
        if attempt['reason']==NO_BOOT and spec['tag']:
            # A fresh native kernel must also have completed its independent CRC diagnostic.
            replay=report['hits']['crc']==report['hits']['crc_ok']==1
        arm=attempt['slot']['arm']
        replay=(replay and attempt['slot']['layer']=='kvm' and attempt.get('build')==spec['build']==cycle.selection(lab)
                and attempt.get('kernel')==spec['images'][arm] and attempt.get('config')==spec['config'])
    # One additional boot per job, including across a restart or a manual retry. No model call.
    replay=(qualification and replay and not job.get('replay_of') and
            sum(a.get('status')=='failed' for a in job['attempts'])==1)
    if replay:
        why='Startup recording incomplete' if attempt['reason']==NO_BOOT else 'Missing Euler value'
        job.update(state='queued', replay_of=attempt['tag'],
                   detail=why+'. Repeating boot '+str(idx+1)+' once. No failed boot credited.')
        label='Qualification retry queued'
    else:
        job.update(state='failed')
        label='Check saved without credit'
    # An early failure can lack a log. Never carry a prior diagnosis forward.
    job.pop('failed_serial',None)
    if report:
        job['failed_serial']=report
    lab.book.event('lab',label,job['detail'],job,tag=attempt['tag'],diagnosis=report)
    if qualification:
        cycle.snapshot(lab,job)


def describe(job, attempt, report, decision):
    """Only fixed labels and marker counts may be sent to the reviewer."""
    info=report.get('capture')
    reason=attempt.get('reason','')
    if report.get('diagnostics'):
        kind,summary='diagnostics','Guest or runtime diagnostic. Compare the original warning or error locally.'
    elif reason.startswith('Pi disagreement '):
        kind,summary='numeric','A recorded pi value differs from the oracle. A retry cannot clear this discrepancy.'
    elif reason in (MISSING,NO_BOOT) or reason.startswith(('Euler exit','EULER incomplete','Pi EULER expected','Euler frame or checksum')):
        kind,summary=(info['kind'],info['summary']) if info else ('unrecorded','The required recording is missing.')
    elif not report:
        kind,summary='unrecorded','No digest-bound serial recording was available.'
    elif reason.startswith(('Podman exit','Guest deadline','Short serial')):
        kind,summary='runtime','Guest runtime or log write failed.'
    else:
        kind,summary='validation','Guest verification failed. The saved attempt retains the exact failure.'
    ctrl=attempt.get('start_control')
    return dict(step=attempt['step'],arm=attempt['slot']['arm'],attempt=len(job['attempts']),
                kind=kind,summary=summary,decision=decision,control=bool(isinstance(ctrl,dict) and ctrl.get('serial_drain')),
                serial=info)


def finish_incomplete(job):
    job.update(state='failed',detail='Qualification incomplete. No credit for slots '+
               ', '.join(map(str,job['skipped']))+'.')


def recover_slot(lab,job,attempt,report,replay):
    """Two retries per recoverable slot. A genuine disagreement stays disqualified."""
    import cycle
    step=attempt['step']
    slot=attempt['slot']
    spec=job['qualification']
    arm=slot['arm']
    why=attempt['reason']
    same=(slot['layer']=='kvm' and attempt.get('build')==spec['build']==cycle.selection(lab) and
          attempt.get('kernel')==spec['images'][arm] and attempt.get('config')==spec['config'])
    hits=report.get('hits',{})
    count=sum(a['step']==step and a['status']=='failed' for a in job['attempts'])
    clean=(same and attempt.get('exit')==0 and attempt.get('forced_stop') is False and
           not report.get('diagnostics') and not lab.pending and bool(report))
    # A missing or interleaved PID 1 marker can precede a missing Euler line.
    # Retest in a new guest only. Never reconstruct a line or credit the bad attempt.
    missing=(clean and why==MISSING and report['startup'] in ('absent','split','embedded','exact')
             and hits['done']==hits['child']==1 and not hits['value'] and hits['marker']<=1
             and report['capture']['child_records']==1 and not report['conflicts'])
    recoverable=(clean and (replay or missing) and not report['conflicts'] and
                 (not spec['tag'] or hits['crc']==hits['crc_ok']==1))
    # Setup or identity failures must not launch unverified images. Retrying
    # an observed guest fault is diagnostic only, even if the retry passes.
    retryable=(same and not attempt.get('forced_stop') and
               'command' in attempt and 'exit' in attempt and not lab.pending)
    retryable=retryable or clean
    if same and report.get('pit_only') and attempt.get('exit')==0 and attempt.get('forced_stop') is False and count<=2:
        recoverable=True
    if not recoverable:
        job.setdefault('quarantine',{})[str(step)]=attempt['tag']
    if count<=2 and retryable and recoverable:
        job.update(state='queued',replay_of=attempt['tag'],
                   detail=f'Repeating boot {step} (retry {count}/2). Failed attempt excluded.'+
                   ('' if recoverable else ' Diagnostic only.'))
        label='Qualification retry queued'
        decision='Discarded. Retry same slot.' if recoverable else 'Diagnostic retry only. Slot held.'
    else:
        job.setdefault('skipped',[]).append(step)
        if step<len(job['plan']) and same and retryable:
            job.update(state='queued',detail=f'Slot {step} excluded. Continuing with slot {step+1}.')
            decision='Excluded. Continue with the next slot.'
        else:
            finish_incomplete(job)
            decision='Excluded. Hand off the saved evidence.'
        label='Qualification slot excluded'
    item=describe(job,attempt,report,decision)
    job.setdefault('triage',[]).append(item)
    job.pop('failed_serial',None)
    if report:job['failed_serial']=report
    lab.book.event('lab',label,job['detail'],job,tag=attempt['tag'],diagnosis=report)
    cycle.snapshot(lab,job)
    if job['state']=='failed':lab.relay.review_failed(job)


def accept_slot(job,attempt,result):
    """A clean retry cannot conceal a previous numeric, kernel, or integrity fault."""
    step=attempt['step']
    if str(step) in job.get('quarantine',{}):
        attempt.update(status='diagnostic',diagnostic_result=result)
        job.setdefault('skipped',[]).append(step)
    else:
        job['done'].append(result)
        attempt.update(status='verified')
    if job.get('skipped') and step==len(job['plan']):
        finish_incomplete(job)
    elif step<len(job['plan']):
        job.update(state='queued',detail='Next boot queued')
    else:
        try:job['summary']=runner.summarize(job)
        except Exception:
            job['done'].pop()
            raise
        job.update(state='complete',detail='Protocol verified · promotion held')
