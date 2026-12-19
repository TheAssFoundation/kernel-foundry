# SPDX-License-Identifier: GPL-2.0-only
"""Reproduce the independent review on host compiler output. No Kbuild or guest credit."""
import base64
import collections
import contextlib
import io
import json
import os
from pathlib import Path
import random
import subprocess
import sys
import tempfile
from unittest.mock import patch

if not __debug__:raise SystemExit("Assertions required")
PILOT = Path(__file__).resolve().parents[1]/'pilot'
sys.path.insert(0,str(PILOT))
import audit
os.environ['LC_ALL']='C'
RUSTC=os.environ.get('RUSTC','rustc')
# Isolated compile-only host samples. Kbuild supplies its own target and flags in the real recipe.
REAL = [('bbp','foundry_bbp','kf_bbp'),('candidate','foundry_math','int_pow,int_sqrt,num_digits'),
        ('corrected','foundry_math','int_pow,int_sqrt,num_digits'),('crc16','foundry_crc16','crc16'),
        ('crc7_be','foundry_crc7_be','crc7_be')]
GOOD={'plain function','table in .rodata','table in .rodata, linked','plain function, linked',
      'function marked hidden'}
REFUSALS={
    'wrong export list':'expected exports','call to another symbol':'expected only',
    'jump to a local helper':'unrecognized relocation','one function returns directly':'return mitigation',
    'relocation field not zero':'relocation bounds','relocation crosses the function end':'relocation bounds',
    'two relocations overlap':'overlapping relocations','table in .data':'unrecognized relocation',
    'table reference before .rodata':'missing object table','table bytes differ in the image':'square-root table mismatch',
    'one opcode byte differs in the image':'opcode mismatch','function longer in the image':' length',
    'candidate math vs corrected image':' length'}
scratch=tempfile.TemporaryDirectory(prefix='foundry-objects-')
T=Path(scratch.name).resolve()
os.chdir(T)
(T/'out').mkdir()
(T/'out/rustc.txt').write_bytes(subprocess.check_output([RUSTC,'-vV']))
print(audit.read('objdump','--version').splitlines()[0])
audit.compile_reader(RUSTC)
TOOL=T/'foundry_objcheck'
WORK=T
observed=collections.Counter()
cases=set()

def check(label,obj,names,image=None):
    linked=image is not None
    audit.image=image/'vmlinux' if linked else Path('vmlinux')
    path=T/'receipts'/str(len(cases))
    path.mkdir(parents=True)
    assert label not in cases
    cases.add(label)
    log=io.StringIO()
    with contextlib.redirect_stderr(log):
        try:
            data=audit.dual_check(path,obj,names.split(','),linked,TOOL,audit.h(obj))
        except ValueError as exc:
            pair=json.loads(base64.b64decode(log.getvalue().split()[1]))
            reason=REFUSALS.get(label)
            assert reason and all(reason in pair[k].get('refusal','') for k in ('audit','objcheck')), (label,pair,exc)
            return
    assert label not in REFUSALS and data,label
    assert json.loads((path/(obj.name+'.audit.json')).read_bytes())==json.loads((path/(obj.name+'.objcheck.json')).read_bytes())
    dis=audit.read('objdump','-drwz',obj)
    counts=audit.instructions(obj,dis)
    if not linked and label.endswith('.o'):
        observed.update(counts)
        # A saved .dis references the original Kbuild path, even after extraction.
        saved=path/obj.name
        saved.write_bytes(obj.read_bytes())
        assert audit.instructions(saved,dis.replace(str(obj)+':','lib/math/'+obj.name+':',1))==counts

for folder,stem,names in REAL:
    src='foundry/candidate' if folder=='candidate' else folder
    (T/folder).mkdir()
    obj=T/folder/(stem+'.o')
    subprocess.run([RUSTC,'--edition=2021','--crate-type=rlib','--crate-name',stem,'--emit=obj',
                    '-Cpanic=abort','-Coverflow-checks=y','-Copt-level=s','-Cno-redzone=y',
                    '-Ccode-model=kernel','-Crelocation-model=static','-Ccodegen-units=1',
                    '-Zfunction-return=thunk-extern','-Zpatchable-function-entry=16,16',
                    PILOT/(src+'.rs'),'-o',obj],env=dict(os.environ,RUSTC_BOOTSTRAP='1'),check=True)
    check(f'{folder}/{stem}.o',obj,names)
print('PASS five host objects',sum(observed.values()),'instructions',len(observed),'mnemonics',' '.join(sorted(observed)))

def asm(name, text):
    src = T/(name + '.S'); src.write_text(text)
    subprocess.run(['gcc', '-c', str(src), '-o', str(T/(name + '.o'))], check=True)
    return T/(name + '.o')
THUNK = asm('thunk', '\t.text\n\t.globl __x86_return_thunk\n\t.type __x86_return_thunk,@function\n__x86_return_thunk:\n\tret\n\tint3\n\t.size __x86_return_thunk,.-__x86_return_thunk\n')
def link(name, objects):
    d = T/('image-' + name); d.mkdir()
    subprocess.run(['ld', '-o', str(d/'vmlinux'), '-Ttext=0xffffffff81000000', '--section-start=.rodata=0xffffffff81200000', '-e', '__x86_return_thunk',
                    str(THUNK), *map(str, objects)], check=True, capture_output=True)
    return d
print('Part 2. Real pilot objects against a small linked image (audit.py verify_obj with linked=True)')
for arm in ('candidate', 'corrected'):
    image = link(arm, [WORK/'bbp/foundry_bbp.o', WORK/arm/'foundry_math.o', WORK/'crc16/foundry_crc16.o', WORK/'crc7_be/foundry_crc7_be.o'])
    for folder, stem, names in REAL:
        if folder in ('candidate', 'corrected') and folder != arm: continue
        check(f'{arm} image, {stem}.o', WORK/folder/(stem + '.o'), names, image)
other = link('swap', [WORK/'bbp/foundry_bbp.o', WORK/'corrected/foundry_math.o'])
check('candidate math vs corrected image', WORK/'candidate/foundry_math.o', 'int_pow,int_sqrt,num_digits', other)

print('Part 3. Hand-assembled objects')
F = '\t.text\n\t.globl f\n\t.type f,@function\nf:'
END = '\n\t.size f,.-f\n'
J = '\tjmp __x86_return_thunk'
plain = asm('plain', F + '\tmov %rdi,%rax\n' + J + END)
check('plain function', plain, 'f')
check('wrong export list', plain, 'f,g')
check('call to another symbol', asm('extra', F + '\tcall other\n' + J + END), 'f')
check('jump to a local helper', asm('helper', '\t.section .text.helper,"ax",@progbits\n\t.type helper,@function\nhelper:' + J + '\n\t.size helper,.-helper\n' + F + '\tjmp helper' + END), 'f')
check('one function returns directly', asm('direct', F + '\tmov %rdi,%rax\n\tret' + END + '\t.globl g\n\t.type g,@function\ng:' + J + '\n\t.size g,.-g\n'), 'f,g')
check('relocation field not zero', asm('nonzero', F + '\t.byte 0xe9\n\t.reloc ., R_X86_64_PLT32, __x86_return_thunk-4\n\t.long 1' + END), 'f')
check('two relocations overlap', asm('overlap', F + '\t.byte 0xe9\n\t.reloc ., R_X86_64_PLT32, __x86_return_thunk-4\n\t.reloc .+2, R_X86_64_PLT32, __x86_return_thunk-4\n\t.long 0\n\t.long 0' + END), 'f')
check('relocation crosses the function end', asm('straddle', F + J + '\n\t.byte 0x90\n\t.reloc ., R_X86_64_PLT32, __x86_return_thunk-4\n\t.byte 0,0' + END + '\t.byte 0,0\n'), 'f')
RO = '\t.section .rodata\ntable:\t.quad 0x1111111111111111, 0x2222222222222222\n'
table = asm('table', RO + F + '\tmovq $table+8, %rax\n' + J + END)
check('table in .rodata', table, 'f')
check('table in .data', asm('data', '\t.data\nvar:\t.quad 5\n' + F + '\tmovq $var, %rax\n' + J + END), 'f')
check('table reference before .rodata', asm('before', RO + F + '\tmovq $table-8, %rax\n' + J + END), 'f')
check('table in .rodata, linked', table, 'f', link('table', [table]))
check('table bytes differ in the image', table, 'f', link('table2', [asm('table2', RO.replace('0x2222222222222222', '0x3333333333333333') + F + '\tmovq $table+8, %rax\n' + J + END)]))
check('plain function, linked', plain, 'f', link('plain', [plain]))
check('one opcode byte differs in the image', plain, 'f', link('plain2', [asm('plain2', F + '\tmov %rsi,%rax\n' + J + END)]))
check('function longer in the image', plain, 'f', link('plain3', [asm('plain3', F + '\tmov %rdi,%rax\n\tnop\n' + J + END)]))
hidden = asm('hidden', '\t.text\n\t.globl f\n\t.hidden f\n\t.type f,@function\nf:' + J + END)
check('function marked hidden',hidden,'f')
assert GOOD|REFUSALS.keys()<=cases and len(cases)==31
print('PASS eight linked object comparisons, wrong image, 16 Appendix C cases and hidden visibility')

def refused(fn,expected):
    try:fn()
    except ValueError as exc:
        assert expected in str(exc),(expected,exc)
        return
    raise AssertionError(expected)

bad=['lcall *(%rax)','lretq','iretq','retw','fldz','fadds (%rdi)','emms','kmovw %k1,%k2',
     '.byte 0x0f,0xff,0xc0','jmp *%rax','syscall','call f','call *%rax','ret','ret $8',
     'addps %xmm1,%xmm0','fadd %st(1),%st','paddb %mm1,%mm0','mov %cr0,%rax']
for i,ins in enumerate(bad):
    obj=asm('unsupported'+str(i),F+'\t'+ins+'\n'+J+END)
    refused(lambda:audit.instructions(obj,audit.read('objdump','-drwz',obj)),'unsupported instruction')
cs=asm('prefix',F+'\tcs jmp __x86_return_thunk'+END)
assert audit.instructions(cs,audit.read('objdump','-drwz',cs))=={'cs jmp':1}
wrong=asm('wrong_field',F+'\t.byte 0xb8\n\t.reloc ., R_X86_64_PLT32, __x86_return_thunk-4\n\t.long 0'+END)
refused(lambda:audit.instructions(wrong,audit.read('objdump','-drwz',wrong)),'return thunk requires jmp')
dis=audit.read('objdump','-drwz',plain)
for x in (dis.replace('mov ','(bad) '),dis.replace('mov ','cs mov '),dis+'disassembler noise\n'):
    assert x!=dis
    refused(lambda:audit.instructions(plain,x),'unsupported instruction')
refused(lambda:audit.instructions(plain,'\n'.join(dis.splitlines()[:-1])),'incomplete instruction')
print('PASS 19 unsupported instructions, explicit (bad), unsupported prefix, malformed and missing lines, cs jmp and misplaced thunk')

# A missing reader, a refusal, a type mismatch or an unequal value must stop
# the gate. Both outputs must survive in the arm directory and the failure log.
def gate(reader):
    audit.dual_check(T,plain,['f'],False,reader,audit.h(plain))
log=io.StringIO()
with contextlib.redirect_stderr(log):
    refused(lambda:gate(T/'missing-reader'),'plain.o objcheck')
    changed=T/'different-reader'
    changed.write_bytes(TOOL.read_bytes()+b'x')
    refused(lambda:gate(changed),'plain.o objcheck reader changed after compilation')
    for change,key in ((['g'],'exports'),(['x'],'undefined'),('0'*64,'object_sha256'),(True,'size')):
        other=audit.object_record(plain,['f'],False)
        if key=='size':other['functions'][0][key]=change
        else:other[key]=change
        with patch.object(audit,'rust_record',return_value=other):
            refused(lambda:gate(TOOL),'plain.o readers differ at '+('functions[0].' if key=='size' else '')+key)
        assert json.loads((T/'plain.o.objcheck.json').read_bytes())==other
    with patch.object(audit,'object_record',side_effect=ValueError('fixture refusal')):
        refused(lambda:gate(TOOL),'plain.o audit fixture refusal')
pairs=[json.loads(base64.b64decode(x.split()[1])) for x in log.getvalue().splitlines()]
assert len(pairs)==7 and all(x['audit']!=x['objcheck'] for x in pairs)
assert pairs[-1]['audit']==json.loads((T/'plain.o.audit.json').read_bytes())
assert pairs[-1]['objcheck']==json.loads((T/'plain.o.objcheck.json').read_bytes())
print('PASS seven one-sided or mismatched verdicts refused with both decisions preserved')

good=(T/'corrected/foundry_math.o').read_bytes()
victim=T/'victim.o'
def decision(data):
    victim.write_bytes(data)
    p=subprocess.run([TOOL,victim,'int_pow,int_sqrt,num_digits'],capture_output=True,timeout=4)
    assert p.returncode in (0,1) and b'panicked' not in p.stderr,(p.returncode,p.stderr)
    if p.returncode:
        assert p.stderr.startswith(b'HOLD ') and len(p.stderr.splitlines())==1 and not p.stdout
    else:
        assert json.loads(p.stdout)['object_sha256']==audit.h(victim) and not p.stderr
    return p.returncode
truncated=range(0,len(good),7)
assert all(decision(good[:n]) for n in truncated)
rng=random.Random(20261219)
refused_count=0
for _ in range(4000):
    data=bytearray(good)
    for _ in range(rng.choice((1,1,2,8))):data[rng.randrange(len(data))]=rng.randrange(256)
    refused_count+=decision(data)
print('PASS',len(truncated),'truncations refused, 4000 seeded changes,',refused_count,'refused,',
      4000-refused_count,'parsed, zero crashes. No kernel or qualification credit.')
# End-to-end receipt replay. All functions, linked sections, disassemblies and
# reader results here are real host outputs. Kbuild metadata is a local fixture.
def rehearse():
    import shutil
    import tarfile
    os.environ['HOME']=str(T)
    here=Path(__file__).resolve().parent
    src=here.parent
    sys.path[:0]=[str(here),str(src),str(src/'src'),str(src.parent/'ForgeLab/src'),str(src/'stage/after/staged/src')]
    import stage5, round6, forge_build as kit, installer, runner
    root=T/'host-layout'
    root.mkdir()
    kit.BASE=stage5.STAGED
    kit.PILOT=PILOT
    round6.build_fixture(root,5)
    out=root/'out'
    shutil.copyfile(T/'out/rustc.txt',out/'rustc.txt')
    shutil.copyfile(T/'out/objcheck-compiler.json',out/'objcheck-compiler.json')
    link('reference',[T/'bbp/foundry_bbp.o'])
    manifest=json.loads((out/'manifest.json').read_bytes())
    def save(p,o):p.write_text(json.dumps(o,sort_keys=True))
    for arm in (*kit.ARMS,'check-candidate','check-corrected'):
        pre=arm.startswith('check-')
        target=arm.removeprefix('check-')
        srcdir=out/'1'/arm
        path=srcdir/('objects.json' if pre else 'linked.json')
        doc=json.loads(path.read_bytes())
        audit.image=T/('image-'+target)/'vmlinux'
        functions=[]
        for folder,stem,names in REAL:
            obj=srcdir/(stem+'.o')
            if not obj.exists() or (folder in ('candidate','corrected') and folder!=target):continue
            shutil.copyfile(T/folder/obj.name,obj)
            metadata=srcdir/(obj.name+'.kbuild.json')
            rec=json.loads(metadata.read_bytes())
            rec.update(object_sha256=kit.sha(obj),rustc=(out/'rustc.txt').read_text())
            save(metadata,rec)
            dis=audit.read('objdump','-drwz',obj).replace(str(obj)+':','lib/math/'+obj.name+':',1)
            obj.with_suffix('.dis').write_text(dis)
            obj.with_suffix('.reloc').write_text(audit.read('readelf','-Wrs',obj))
            functions+=audit.dual_check(srcdir,obj,names.split(','),not pre,TOOL,kit.sha(obj))
        if pre:
            doc['objects']=functions
        else:
            shutil.copyfile(audit.image,srcdir/'vmlinux')
            doc.update(rust=functions,vmlinux=kit.sha(audit.image))
            manifest['arms'][arm]=doc
        save(path,doc)
        for file in srcdir.iterdir():
            if file.name not in ('vmlinux','image.bzImage'):
                shutil.copyfile(file,out/'2'/arm/file.name)
    save(out/'manifest.json',manifest)
    stamp=kit.verify_build(out,5)['objcheck']
    bundle=root/'export.tar'
    with tarfile.open(bundle,'w') as f:f.add(out,arcname='.')
    report={}
    work=T/'offline-run'
    work.mkdir()
    # Replace only the Podman process and the live admissions with local fixtures.
    # The real supervisor checks limits, unpacks the tar, and calls both verifiers.
    def test_command(*_):
        return [sys.executable,'-I','-c',
                'import sys;sys.stdout.buffer.write(open(sys.argv[1],"rb").read());'
                'print(("candidate PASS int_pow fixture\\ncorrected PASS int_pow fixture\\n"*2),file=sys.stderr)',str(bundle)]
    status=dict(phase='open',coverage={'promotion':'HOLD'})
    log=io.StringIO()
    with patch.object(kit,'STORE',work),patch.object(kit,'preflight',return_value={}), \
         patch.object(kit,'inputs',return_value=bundle),patch.object(kit,'PIN',kit.sha(bundle)), \
         patch.object(kit,'toolchain',return_value=None),patch.object(kit,'unreal',return_value=[]), \
         patch.object(installer,'read_status',return_value=status),patch.object(runner,'halt'), \
         patch.object(stage5,'test_command',test_command),contextlib.redirect_stdout(log):
        stage5.trial(work,report)
    assert report['evidence']==stamp and report['details'].count('Agreed ')==10
    assert 'Observed instructions' in report['details'] and 'PASS' not in report.get('status','')
    assert not (work/'result.tar').exists() and not list((work/'logs').iterdir())
    print('PASS stage 5 layout with five host objects, three small linked images, simulated Kbuild and trial replay, 28 comparisons and ten disassembly scopes. No native build credit.')
if (PILOT.parent/'stage/after/staged/src/cycle-files.json').is_file():rehearse()

os.chdir(PILOT)
scratch.cleanup()
