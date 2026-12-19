"""Cycle 1.4. Use the real controller checks with tiny synthetic evidence and no native credit."""
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch


def build_fixture(folder,stage):
    """Use the native layout and exact verifier. No Kbuild invocation or boot."""
    import forge_build as kit
    from turn_packet import pack,digest
    out=folder/'out'
    out.mkdir()
    (folder/'build.log').write_text('Synthetic build output. Not a boot. /home/private/build\n')
    (out/'new.config').write_text(''.join('CONFIG_'+k+'=y\n' for k in (
        'RUST','CRC16','CRC7','RUST_OVERFLOW_CHECKS','MITIGATION_RETHUNK','MITIGATION_RETPOLINE')))
    (out/'control.log').write_text(''.join(f'PASS width={i} math=65536 crc16_single=16777216 crc7_single=65536 buffers=65536\n'
                                            for i in (2,11)))
    rust='rustc 1.100.1 (test 2026-11-25) (Arch Linux rust 1:1.100.1-2)\nrelease: 1.100.1\n'
    (out/'rustc.txt').write_text(rust)
    (out/'bindgen.txt').write_text('bindgen 0.73.2\n')
    (out/'gcc.txt').write_text('gcc (GCC) 15.1.0\nCopyright\n')
    flags=['-Coverflow-checks=y','--remap-path-prefix=/home/private/linux=linux']
    cfg=kit.sha(out/'new.config')
    def h(x):return digest(x.encode())
    compiler=dict(source_sha256=kit.sha(kit.PILOT/'foundry_objcheck.rs'),binary_sha256=h('reader'),
                  rustc_sha256=kit.sha(out/'rustc.txt'),compile_ms=1234)
    (out/'objcheck-compiler.json').write_text(pack(compiler))
    manifest=dict(stage=stage,trials=2,promotion='HOLD',arms={})
    for trial in ('1','2'):
        for arm in (*kit.ARMS,'check-candidate','check-corrected'):
            d=out/trial/arm
            d.mkdir(parents=True)
            key=arm.removeprefix('check-')
            pre=arm!=key
            names=[] if key=='reference' else kit.HELPERS[:5 if pre and key=='candidate' else 3 if pre else stage]
            objects={} if arm=='check-corrected' else {'foundry_bbp':['kf_bbp']}
            if names:objects['foundry_math']=names[:3]
            for name in names[3:]:objects['foundry_'+name]=[name]
            items=[]
            for obj,funcs in objects.items():
                token=key+obj
                (d/(obj+'.o')).write_text(token)
                (d/('.'+obj+'.o.cmd')).write_text('secret command')
                rec=dict(version=2,files={".config":cfg},compiler="rustc",rust_flags=flags,object_sha256=h(token),config_sha256=cfg,KBUILD_RUSTFLAGS=flags,
                         cmd_sha256=h('secret command'),argv=flags,rustc=rust,compiler_sha256=h('compiler'))
                (d/(obj+'.o.kbuild.json')).write_text(pack(rec))
                (d/(obj+'.reloc')).write_text('private raw input')
                (d/(obj+'.dis')).write_text('disassembly fixture')
                for name in funcs:
                    rel=[[60,'R_X86_64_PLT32','__x86_return_thunk-0x4']]
                    if name=='int_sqrt':rel.insert(0,[12,'R_X86_64_32S','.rodata+0x8'])
                    item=dict(name=name,size=64,original_sha256=h(token+name),relocations=rel)
                    if not pre:item.update(linked_sha256=h(token+name+'linked'),address='0xffffffff81000000')
                    items.append(item)
                pair=dict(exports=sorted(funcs),undefined=['__x86_return_thunk'],
                          functions=items[-len(funcs):],object_sha256=h(token))
                for ext in ('.o.audit.json','.o.objcheck.json'):(d/(obj+ext)).write_text(pack(pair))
            common=dict(arm=arm,config=cfg,flags=flags)
            if pre:
                (d/'objects.json').write_text(pack(dict(common,objects=items)))
                (d/'kbuild.log.gz').write_bytes(b'fixture')
                continue
            image=arm+('base' if arm=='reference' else str(stage))
            if trial=='1':
                (d/'vmlinux').write_text('elf'+image)
                (d/'image.bzImage').write_text(image)
            doc=dict(common,image=h(image),vmlinux=h('elf'+image),compiled=names,rust=items,probe=h('probe'),
                     archives={'C':1},members=1)
            (d/'linked.json').write_text(pack(doc))
            (d/'members.json').write_text('["fixture"]')
            manifest['arms'][arm]=doc
    (out/'manifest.json').write_text(pack(manifest))
    result=kit.verify_build(out,stage)
    return dict(result,recipe=kit.version(),source=kit.PIN,log=kit.sha(folder/'build.log'))


def run(tmp,rejects):
    import cycle, retry_guard, handoff, reconcile, turn_packet as tp, turn_evidence as te, forge_build as kit
    assert Path.home()==tmp and tmp.name.startswith('cycle-offline-')
    lab=Path(__file__).resolve().parents[2]
    assert kit.version()==te.RECIPE_16 and kit.version() not in reconcile.OLD_RECIPES and reconcile.RECIPE_133==te.RECIPE_133
    for evidence,pin in ((te.RELEASE_13,reconcile.RECIPE_13),(te.RELEASE_133,te.RECIPE_133)):
        f=lab/evidence['file']
        assert kit.sha(f)==evidence['sha256'] and kit.read(f)['pilot']==pin
    native=kit.read(lab/te.RELEASE_133['file'])
    for arm,detail in native['arm_receipts'].items():
        for item in detail['linked_rust']:
            fields=te.function_summary(item)
            assert fields['linked_sha256']==item['linked_sha256']
            assert fields['original_sha256']==item['original_sha256']
        for obj,value in native['prelink'].get(arm,{}).items():
            if obj in detail['objects']:assert detail['objects'][obj]['object']==value
    store=tmp/'round6'
    root=store/'KernelFoundryTesting'
    (root/'vault').mkdir(parents=True)
    (root/'plan.json').write_text('[{"id":"BUILDER","task":"test handoff"}]')
    (root/'AGENTS.md').write_text('Manual only. Never transmit this file.')
    agents=root/tp.AGENTS
    agents.parent.mkdir(parents=True)
    default=tp.standing_rules(root)[0]
    assert default['sha256']==kit.sha(kit.BASE/'src/AGENTS.md')
    for raw in (b'',b'\xff',b'y'*8193,b'password=private-text'):
        agents.write_bytes(raw)
        rules,notice=tp.standing_rules(root)
        assert rules==default and 'skipped' in notice
    agents.unlink()
    agents.symlink_to(root/'AGENTS.md')
    assert tp.standing_rules(root)[0]==default
    agents.unlink()
    agents.write_bytes(('Use the supplied excerpts.\r\n'+'π'*2000).encode())
    agents.chmod(0o600)
    (root/tp.BRIEF).write_text('Check this research once.')
    print('PASS release evidence pins, private manual guide isolation, missing, redirected and invalid AGENTS fallback')

    rows=[dict(seq=n,note='seed',state='OPEN',type='work',actor='owner',case='BUILDER',
               hash=tp.digest(str(n).encode()),artifacts=[]) for n in range(1,79)]
    for i in range(8):
        data=('π'*15000+str(i)).encode()
        name='records/primary'+str(i)+'.log'
        (root/'records').mkdir(exist_ok=True)
        (root/name).write_bytes(data)
        rows[0]['artifacts'].append(dict(source=name,path=name,sha256=tp.digest(data)))

    def save(actor,folder,raw,text,state):
        val=tp.digest(raw)
        (root/'vault'/val).write_bytes(raw)
        (folder/'receipt.json').write_bytes(raw)
        row=dict(seq=len(rows)+1,prev=rows[-1]['hash'],actor=actor.title(),state=state,case='BUILDER',type='work',
                 note=text,hash=tp.digest((text+val).encode()),artifacts=[dict(path='vault/'+val,sha256=val,
                                              source='inbox/shared/'+actor+'/'+val+'/receipt.txt')])
        rows.append(row)
        return row

    def packet(actor):
        prompt,pkt=tp.make_packet(root,rows,dict(text=rows[-1]['note'],n=len(rows)),actor,'fixture')
        assert len(prompt.encode())<=230000
        sent=json.loads(prompt.split('\n')[-1])
        assert sent['agents']==pkt['agents'] and 'Manual only' not in prompt
        assert all(x not in prompt for x in ('/home/private','secret command','private raw input'))
        names={v['file']:v for v in sent['files'].values()}
        assert set(sent['cycle']['handoff_files'])=={k for k in names if k.startswith('cycle/')}
        audit=names['cycle/audit.py']
        assert names['cycle/foundry_objcheck.rs']['sha256']==kit.sha(kit.PILOT/'foundry_objcheck.rs')
        assert not audit['truncated'] and audit['sha256']==kit.sha(kit.PILOT/'audit.py')
        source=names['cycle/forge_build.py']
        assert source['truncated'] and source['sha256']==kit.sha(kit.BASE/'src/forge_build.py')
        excerpt=source['excerpts'][0]
        idx=excerpt['first_line']-1
        actual=(kit.BASE/'src/forge_build.py').read_text().splitlines(keepends=True)
        assert ''.join(actual[idx:]).startswith(excerpt['text']) and 'Prelink and linked input differ' in excerpt['text']
        return pkt

    def fresh(actor):
        path=cycle.directory(actor+'-'+rows[-1]['hash'][:10]+'-1122334455')
        path.mkdir(parents=True)
        return path

    with (patch.object(cycle,'STORE',store),patch.object(retry_guard,'STORE',store),patch.object(handoff,'STORE',store),
          patch.object(cycle,'RUNS',store/'runs'),patch.object(cycle,'CURRENT',store/'current.json'),
          patch.object(kit,'execute',lambda relay,f,stage,head:build_fixture(f,stage))):
        old=fresh('codex')
        log=old/'build.log'
        raw=b'Trial 1 \xe2\x80\xa2 Kbuild candidate\n'+b'warning: unreachable \x60pub\x60 item\n'*3
        raw+=b'ValueError: unsupported instruction foundry_math\n'
        log.write_bytes(raw)
        blocked=dict(inputs=reconcile.RECIPE_12,edits={},action='native',stage=3,previous='',status='blocked',
                     summary='old stop',run=old.name,log=kit.sha(log))
        doc=dict(format=cycle.FORMAT,actor='codex',input_ledger=rows[-1]['hash'],run=dict(id=old.name),
                 cycle=blocked,verified_excerpts=[])
        save('codex',old,tp.pack(doc).encode(),'Claude · What stopped the native candidate?', 'BLOCKED')
        sent=packet('claude')
        note=sent['cycle']['maintainer_note']
        assert note['row']==79 and note['log_sha256']==kit.sha(log) and note['log_status']=='verified'
        assert note['evidence']==[te.RELEASE_13,te.RELEASE_133] and 'nine panic' in note['reason']
        assert 'Verified local log' in note['reason'] and 'unsupported instruction foundry_math' in note['reason']
        assert 'diagnostics' in te.release_note(rows[-1],dict(blocked,inputs=reconcile.RECIPE_13),
                                              kit.version(),sent['cycle']['failure'])['reason']
        assert not te.release_note(rows[-1],dict(blocked,pilot_sha256=kit.version()),kit.version(),{})
        assert not te.native_stop(raw.decode().replace('candidate','reference'))
        assert not te.native_stop(raw.decode()+'different error')
        log.write_bytes(raw+b'altered')
        bad=packet('claude')['cycle']
        assert 'not confirmed locally' in bad['maintainer_note']['reason'] and 'tail' not in bad['failure']
        log.unlink()
        assert 'not confirmed locally' in packet('claude')['cycle']['maintainer_note']['reason']
        log.write_bytes(raw)
        print('PASS #79 verified signature and independent evidence, stale, missing, unrelated and same-pilot cases')

        # A later capacity stop with today's pilot must not hide the older release note.
        current=dict(blocked,pilot_sha256=kit.version(),failure_kind='unavailable')
        history=rows+[dict(rows[-1],seq=80)]
        with patch.object(tp,'ledger_receipt',lambda r,row:{'cycle':current} if row['seq']==80 else doc):
            got={'cycle':{}}
            cycle.maintainer_note(got,history,kit.version())
            assert got['cycle']['maintainer_note']==note
        assert 'cycle/foundry/candidate.rs' in sent['cycle']['handoff_files']
        assert 'cycle/candidate.rs' not in sent['cycle']['handoff_files']
        for n,(actor,op,file) in enumerate([('claude','native','recipe.sh'),('codex','crc16','crc16.rs'),
                                  ('claude','crc7_be','crc7_be.rs'),('codex','finish','build-receipts.json')],80):
            folder=fresh(actor)
            pkt=packet(actor)
            sent=pkt['cycle']
            assert sent['next']==op and sent['maintainer_note']==note
            assert ('research_brief' in pkt)==(n<82)
            if n>80:
                assert 'failure' not in sent
                summary=next(f for f in pkt['files'].values() if f['file']=='cycle/build-receipts.json')
                assert summary['ledger']==n-1 and not summary['context_only']
                proof=json.loads(summary['excerpts'][0]['text'])
                assert sent['selected_evidence']['sha256']==summary['sha256']
                assert proof['object_checks_sha256']==sent['build']['objcheck']
                assert 'Python and Rust agreed' in ' '.join(proof['checks_passed'])
                assert 'byte-identical' in ' '.join(proof['checks_passed'])
                for trial in ('1','2'):
                    for arm in ('candidate','corrected'):
                        pre=proof['prelink'][trial+'/'+arm]
                        used=proof['arms'][arm]['input_objects']
                        assert set(pre['matched'])==set(pre['objects']) & set(used)
                        assert all(pre['objects'][key]==used[key] for key in pre['matched'])
                        assert ('foundry_crc16.o' in used)==(n>=82)
                        assert ('foundry_crc7_be.o' in used)==(n>=83)
                        fn=proof['arms'][arm]['functions']['int_sqrt']
                        assert fn['original_sha256']!=fn['linked_sha256'] and fn['relocation_offsets']['R_X86_64_32S']==[12]
                assert ('receipts_sha256' in sent['build'])==(n!=81)
            fid,f=next((k,f) for k,f in pkt['files'].items() if f['file']=='cycle/'+file)
            quote=next(l for l in f['excerpts'][0]['text'].splitlines() if 12<=len(l.strip())<=140)
            v=dict(case='BUILDER',state='REPORTED',action=op,helper='',body='',sources=[dict(id=fid,quote=quote)],
                   finding='Different fixture finding for '+op,analysis='Analysis of the selected diagnostic fixture. No live evidence or credit.',
                   challenge='Independent fixture',question='What does cycle/audit.py check for '+op+'?')
            payload,cites=tp.check_result(v,pkt,actor,rows,dict(id=folder.name))
            expected=kit.sha(agents)
            if n==82:agents.write_text('Review the next supplied excerpt.')
            relay=SimpleNamespace(save=lambda **kw:None,guard=lambda *a:None)
            audit=cycle.implement(relay,folder,v,pkt,rows,cites,payload)
            assert audit['status']==('reviewed' if n==83 else 'linked'),audit['summary']
            assert audit['agents_sha256']==expected==pkt['agents']['sha256']
            assert expected in payload['text'] and 'gcc (GCC) 15.1.0' in payload['text']
            assert audit['compiler_versions']['bindgen']=='bindgen 0.73.2'
            assert json.loads(payload['receipt'])['cycle']==audit
            if n==83:
                assert audit['version_source']=='selected #82'
                break
            if n==80:
                # A legacy selection has no summary digest. It must remain usable as-is.
                audit['result'].pop('receipts_sha256')
                audit.pop('compiler_versions')
                payload['receipt']=tp.pack(dict(json.loads(payload['receipt']),cycle=audit))
            row=save(actor,folder,payload['receipt'].encode(),payload['text'],'REPORTED')
            rec=dict(head=row['hash'],seq=n,tag=folder.name,cycle=audit,receipt=row['artifacts'][0]['source'])
            (folder/'verified.json').write_text(tp.pack(rec))
            cycle.publish(audit,rec,'fixture')
            if n==82:last_build=folder
        print('PASS alternating #80–83 packets, legacy selection, two trials, stage-specific prelink scope, function hashes, compiler rows and finish')
        out=last_build/'out'
        for rel in ['gcc.txt','rustc.txt','1/candidate/linked.json','2/check-candidate/foundry_math.o',
                    '1/check-corrected/objects.json','1/corrected/image.bzImage','control.log']:
            path=out/rel
            original=path.read_bytes()
            path.write_bytes(original+b' ')
            rejects(lambda:packet('claude'))
            path.write_bytes(original)
        agents.write_text('x'*8192)
        (root/tp.BRIEF).write_text('"'*65536)
        maxed=packet('claude')
        assert maxed['agents']['text']=='x'*8192 and 'research_brief' not in maxed
        assert maxed['cycle']['selected_evidence']['row']==82
        print('PASS 7 damaged evidence files refused and 230000-byte packet preserves standing rules and selected evidence')
