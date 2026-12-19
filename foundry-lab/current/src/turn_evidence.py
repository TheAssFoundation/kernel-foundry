"""Bounded, citable handoff from a verified native build. Never export raw commands or paths."""
import json
import re
import forge_build as kit
from turn_packet import PRIVATE, digest, need

# The packaging gate checks these against the published, independent evidence.
RECIPE_16 = '563c7183010cd2b094e1eb675629b09c60f97c77344fc2dc90b75fc60d59be90'
RECIPE_133 = 'a1ee678f40ac7a28e02fbfb27c87c5f32138be96fd21f6ff7331708fb8e7f8f9'
RELEASE_13 = dict(file='research/7.3.8/cycle-1.3.json',
                  sha256='ba4575d57f4c5592a8b513ac93e5885de9da4e7de70bcf2d72d189aef368232c')
RELEASE_133 = dict(file='research/7.3.8/cycle-1.3.3.json',
                   sha256='d6b13cca5a95aa29f83e6336db446c22e1ad35b08c3c433cd9cfe30329756495')
LIMIT = 16384


def native_stop(text):
    """Same narrow signature as installer.previous_native_stop, after digest verification."""
    lines = text.splitlines()
    trial = next((s for s in reversed(lines) if s.startswith('Trial ')), '')
    stop = next((s for s in reversed(lines) if s.strip()), '')
    return (trial == 'Trial 1 • Kbuild candidate' and
            sum(s.startswith('warning: unreachable `pub` item') for s in lines) == 3 and
            stop == 'ValueError: unsupported instruction foundry_math')


def release_note(row, old, pilot, incident):
    from reconcile import RECIPE_12, RECIPE_13
    # Old inputs include edits. Only compare an unedited digest or a known base release.
    previous = old.get('pilot_sha256')
    if not previous:
        previous = ({'1.2':RECIPE_12, '1.3':RECIPE_13, '1.3.3':RECIPE_133}.get(old.get('release'))
                    if old.get('edits') else old.get('inputs'))
    if previous == pilot or not previous:
        return None
    note = dict(context_only=True, row=row['seq'], previous_pilot=previous, pilot=pilot,
                receipt_sha256=row['artifacts'][0]['sha256'], log_sha256=old.get('log') or None,
                log_status=incident['log_status'], evidence=[],
                reason='The maintainer changed the pilot since this stop. Verify the new inputs. '
                       'No matching release diagnosis is available for this failure.')
    if pilot!=RECIPE_16:return note
    reasons = []
    if previous == RECIPE_12:
        if old['action']=='native' and incident.get('native_stop'):
            reasons.append('Verified local log shows the trial 1 candidate stopped at '
                           '"ValueError: unsupported instruction foundry_math" after three visibility warnings. '
                           'The signature alone does not identify the instruction.')
        else:
            reasons.append('The exact candidate stop was not confirmed locally.')
        reasons.append('The independent 1.2 reproduction found nine panic calls in int_sqrt with overflow '
                       'checks enabled. Cycle 1.3 switched to a 32-round square root and module-scoped '
                       'helpers, retaining overflow checks and the no-call audit.')
        note['evidence'].append(RELEASE_13)
    if previous in (RECIPE_12, RECIPE_13):
        reasons.append('1.3.3 aligned corrected int_pow and int_sqrt with edit rules and improved build '
                       'diagnostics. Independent stage 3 trials passed. No owner boot or promotion credit.')
        note['reason']=' '.join(reasons)
    if previous in (RECIPE_12,RECIPE_13,RECIPE_133):
        note['evidence'].append(RELEASE_133)
        note['reason']=' '.join(reasons+['Cycle 1.6 requires both Python and Rust object records and a strict instruction audit. Rebuild all three stages. Older results have no current credit.'])
        note['reader_sha256']=kit.sha(kit.PILOT/'foundry_objcheck.rs')
    return note


def display_version(tool,raw):
    # Keep the original 1.4 rendering for historical summary digests. A vendor
    # suffix outside that alphabet (e.g. a date containing '/') is display-only.
    line=raw.decode('utf-8',errors='replace').partition('\n')[0].strip()
    version=re.search(r'(?<![0-9.])\d+\.\d+(?:\.\d+){0,2}(?![0-9.])',line)
    if line.startswith(tool+' ') and version and not PRIVATE.search(line):
        if re.fullmatch(tool+r' [A-Za-z0-9 .():+_~,\[\]-]{1,146}',line):
            return line
        if len(version[0])<=36:return tool+' '+version[0]
    return tool+' (label withheld, file hashed)'


def toolchain(out):
    """The raw files stay private. Retain their hashes and only safe version lines."""
    versions, files = {}, {}
    for tool in ('rustc','gcc','bindgen'):
        name=tool+'.txt'
        raw=kit.checked(out/name,16384).read_bytes()
        need(raw.strip(),'Empty version file '+name)
        versions[tool]=display_version(tool,raw)
        files[name]=digest(raw)
    return versions,files


def probe_versions(log):
    """Use only the controller prologue, never diagnostics mixed into a later log."""
    with kit.checked(log,33*1024**2).open('rb') as f:
        line=f.readline(1024)
    need(line.startswith(b'KF_TOOLCHAIN ') and line.endswith(b'\n'),'No container version prologue')
    values=json.loads(line[len(b'KF_TOOLCHAIN '):])
    need(isinstance(values,dict) and values and set(values)<={'rustc','gcc','bindgen'},'Bad tool list')
    versions,hashes={},{}
    for tool,item in values.items():
        need(isinstance(item,list) and len(item)==2 and all(isinstance(v,str) for v in item)
             and len(item[0])<=36 and re.fullmatch(r'\d+\.\d+(?:\.\d+){0,2}',item[0])
             and re.fullmatch(kit.HEX,item[1]), 'Bad version receipt')
        versions[tool]=tool+' '+item[0]
        hashes[tool+'.txt']=item[1]
    return versions,hashes


def failed_versions(folder,audit):
    for fn,source,name in ((toolchain,'unverified output','out'),(probe_versions,'container before build','build.log')):
        try:
            versions,hashes=fn(folder/name)
        except (OSError,ValueError,RuntimeError):
            continue
        audit.update(compiler_versions=versions,version_source=source,version_file_sha256=hashes)
        return
    audit['version_source']='no compiler evidence captured'


def function_summary(item):
    name=item['name']
    size=item['size']
    need(name in kit.HELPERS+['kf_bbp'] and type(size)==int and size>0 and
         re.fullmatch(kit.HEX,item['original_sha256']) and re.fullmatch(kit.HEX,item['linked_sha256']),
         'Invalid linked function identity')
    fields={}
    for offset,kind,_ in item['relocations']:
        need(kind in ('R_X86_64_PLT32','R_X86_64_32S') and type(offset)==int and 0<=offset<=size-4,
             'Invalid relocation receipt')
        fields.setdefault(kind,[]).append(offset)
    return dict(size=size,original_sha256=item['original_sha256'],linked_sha256=item['linked_sha256'],
                relocation_offsets=fields)


def summary(out,result):
    """Run only after verify_build. Cross-check every displayed field with its source."""
    raw=kit.checked(out/'manifest.json',4000000).read_bytes()
    need(digest(raw)==result['manifest'],'Changed native manifest')
    manifest=json.loads(raw)
    versions,version_hashes=toolchain(out)
    from cycle_pilot.build_log import diagnose
    console=kit.checked(out.parent/'build.log',32*1024**2).read_bytes()
    need(digest(console)==result['log'] and not diagnose(0,console.decode(errors='replace')),
         'Build console differs or contains a blocking diagnostic')
    data=dict(stage=result['stage'],trials=2,promotion='HOLD',manifest_sha256=result['manifest'],
              prelink_sha256=result['prelink'],build_log_sha256=result['log'],
              compiler_versions=versions,version_file_sha256=version_hashes,
              scope='Selected diagnostic build only. No boot or qualification credit.',
              build_log_bytes=len(console),
              object_checks_sha256=result['objcheck'],reader=result['reader'],
              checks_passed=[
                  'Python and Rust agreed on exports, undefined names, object hashes and functions before and after linking. The Python instruction check passed.',
                  'The saved build console matches its digest and passed the pilot diagnostic filter.',
                  'Both trials agree on linked records and Rust input bytes for each arm.',
                  'All arms share config, probe and KBUILD_RUSTFLAGS. Overflow checks are on.',
                  'Three distinct images, expected helper sets and Kbuild object and command receipts checked.',
                  'Each prelink object used in its corresponding arm is byte-identical to the linker input.',
                  'The pilot checked exports, allowed relocations and relocated function bytes against vmlinux.',
                  'Both differential control lines passed. See cycle/control.log.'],
              interpretation='Prelink has candidate BBP and CRC objects and both math objects. Only the '
                  'listed matched objects were compared to that arm. Offsets are zero-based four-byte fields '
                  'within the function. Relocation can change the linked function hash.',
              arms={},prelink={})
    compilers=set()

    def obj_hash(folder,name):
        rec=kit.read(folder/(name+'.kbuild.json'))
        value=kit.sha(kit.checked(folder/name))
        need(rec['object_sha256']==value and digest(rec['rustc'].encode())==version_hashes['rustc.txt']
             and re.fullmatch(kit.HEX,rec['compiler_sha256']),'Object or compiler receipt mismatch')
        compilers.add(rec['compiler_sha256'])
        return value

    for arm in kit.ARMS:
        linked=manifest['arms'][arm]
        names=['foundry_bbp.o']
        if arm!='reference':
            names+=['foundry_math.o']+['foundry_'+k+'.o' for k in kit.HELPERS[3:result['stage']]]
        inputs={}
        linked_hashes={}
        functions={v['name']:function_summary(v) for v in linked['rust']}
        for trial in ('1','2'):
            folder=out/trial/arm
            link=kit.checked(folder/'linked.json',4000000).read_bytes()
            need(json.loads(link)==linked,'Changed linked record')
            linked_hashes[trial]=digest(link)
            for name in names:
                value=obj_hash(folder,name)
                need(inputs.setdefault(name,value)==value,'Object changed across trials')
            if arm=='reference':
                continue
            check=out/trial/('check-'+arm)
            pre=['foundry_math.o'] if arm=='corrected' else [
                'foundry_bbp.o','foundry_math.o','foundry_crc16.o','foundry_crc7_be.o']
            objects={name:obj_hash(check,name) for name in pre}
            matched=sorted(objects.keys() & inputs.keys())
            need(all(objects[n]==inputs[n] for n in matched),'Prelink and linked input differ')
            prelink=kit.checked(check/'objects.json',4000000).read_bytes()
            records=json.loads(prelink)['objects']
            for record in records:
                f=functions.get(record['name'])
                if f:
                    need(record['original_sha256']==f['original_sha256'] and record['size']==f['size'],
                         'Prelink and linked input function differ')
            data['prelink'][trial+'/'+arm]=dict(objects_json_sha256=digest(prelink),objects=objects,matched=matched)
        data['arms'][arm]=dict(linked_json_sha256=linked_hashes,input_objects=inputs,functions=functions)
    need(len(compilers)==1,'Different rustc binaries across native receipts')
    data['rustc_binary_sha256']=compilers.pop()
    # Stable lines let the receiving agent quote one object, function or check.
    text=json.dumps(data,sort_keys=True,indent=2,ensure_ascii=False)
    need(len(text.encode())<=LIMIT,'Build receipt summary exceeds its budget')
    if 'receipts_sha256' in result:
        need(digest(text.encode())==result['receipts_sha256'],'Changed linked receipt summary')
    return text
