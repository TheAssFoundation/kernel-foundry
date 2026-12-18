# SPDX-License-Identifier: GPL-2.0-only
"""Linux 7.3.8 x86-64, per-object prelink receipts in the disposable Kbuild output."""
import hashlib,json,os,re,shlex,shutil,subprocess,sys,tempfile
from pathlib import Path
def need(ok,why):
    if not ok:raise ValueError(why)
def digest(p):
    p=Path(p)
    need(p.is_file() and not p.is_symlink() and p.stat().st_size>0,'missing or linked input '+str(p))
    with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def store(p,record):
    with tempfile.NamedTemporaryFile('w',dir=p.parent,delete=False) as w:
        json.dump(record,w,sort_keys=True,indent=2);w.write('\n');w.flush();os.fsync(w.fileno())
    os.replace(w.name,p)
def config():
    cfg=Path('.config')
    lines=cfg.read_text().splitlines()
    need('CONFIG_RUST=y' in lines and 'CONFIG_X86_64=y' in lines,'CONFIG_RUST=y and x86-64 required. Give the new config a distinct pin.')
    ver=next((int(s.split('=')[1]) for s in lines if s.startswith('CONFIG_RUSTC_VERSION=')),0)
    need('CONFIG_RUST_OVERFLOW_CHECKS=y' in lines,'kernel overflow checks disabled')
    need(ver>0,'Rust compiler version absent')
    return lines,ver
def snapshot(obj,source,raw,effective,compiler):
    lines,ver=config()
    need(obj.name in ('foundry_math.o','foundry_bbp.o','foundry_crc16.o','foundry_crc7_be.o') and source.name==obj.stem+'.rs','unexpected object')
    args,flags=shlex.split(raw),shlex.split(effective)
    need(args and flags[:len(args)]==args,'effective flags differ from KBUILD_RUSTFLAGS')
    need([x for x in flags if 'overflow-checks' in x.replace('_','-')]==['-Coverflow-checks=y'],
         'expected exactly one -Coverflow-checks=y')
    # Only the kernel-defined built-in suffix for this x86 image is supported.
    suffix=['-Zfunction-sections=y'] if 'CONFIG_LD_DEAD_CODE_DATA_ELIMINATION=y' in lines else []
    need(flags[len(args):] in (suffix+['@./include/generated/rustc_cfg'],suffix+['@include/generated/rustc_cfg']),'extra effective Rust flags or missing configuration response file')
    need(len([a for a in args if a.startswith('--target=')])==1 and any(a in ('--target=./scripts/target.json','--target=scripts/target.json') for a in args),'wrong kernel target')
    need(any(a.startswith('-Ctarget-feature=') and '-sse' in a and '-avx' in a for a in args),'missing x86 feature restrictions')
    need('-Cno-redzone=y' in args and '-Ccode-model=kernel' in args,'missing kernel ABI flags')
    need('CONFIG_MITIGATION_RETHUNK=y' not in lines or '-Zfunction-return=thunk-extern' in args,'return thunk required')
    need('CONFIG_X86_KERNEL_IBT=y' not in lines or '-Zcf-protection=branch' in args,'IBT required')
    need(len(shlex.split(compiler))==1,'unsupported rustc wrapper')
    exe=shutil.which(compiler)
    need(exe and Path(exe).is_file(),'missing selected rustc')
    rustc=subprocess.check_output([exe,'-vV'],text=True)
    match=re.search(r'^release: (\d+)\.(\d+)\.(\d+)',rustc,re.M)
    need(match and sum(int(a)*b for a,b in zip(match.groups(),[100000,100,1]))==ver,'compiler differs from config')
    files=['.config','include/config/auto.conf','include/generated/rustc_cfg','scripts/target.json','rust/libcore.rmeta','rust/.core.o.cmd',str(source)]
    ids={f:digest(f) for f in files}
    target=json.loads(Path('scripts/target.json').read_bytes())
    need(target.get('arch')=='x86_64' and target.get('rustc-abi') in ('softfloat','x86-softfloat'),'incompatible target ABI')
    need('CONFIG_MITIGATION_RETPOLINE=y' not in lines or '+retpoline-external-thunk' in target.get('features',''),'retpoline target missing')
    need('CONFIG_RUST=y' in Path('include/config/auto.conf').read_text().splitlines(),'stale auto.conf')
    need('scripts/target.json' in Path('rust/.core.o.cmd').read_text().splitlines()[0],'core target unverified')
    return dict(version=2,config_sha256=ids['.config'],files=ids,compiler=compiler,rustc=rustc,
                compiler_sha256=digest(Path(exe).resolve()),KBUILD_RUSTFLAGS=args,rust_flags=flags)
def check_command(saved,obj,source,data):
    lhs,sep,rhs=saved.partition(':=')
    need(sep and lhs.strip()=='savedcmd_'+str(obj),'no saved Rust command')
    tokens=shlex.split(rhs.split(' ; ',1)[0].strip().rstrip(';'))
    need(len(tokens)>3 and tokens[0].startswith('OBJTREE=') and tokens[1].startswith('RUST_MODFILE=') and tokens[2]==data['compiler'],'unexpected compiler command')
    flags=data['rust_flags'];end=3+len(flags)
    need(tokens[3:end]==flags,'ordered effective flags differ from saved command')
    tail=tokens[end:]
    need('--emit=obj='+str(obj) in tail and str(source) in tail and '--sysroot=/dev/null' in tail,'missing native Rust emission')
    need(not any(t.startswith(('-C','--target','-Zfunction-return','-Zpatchable','-Zcf-protection','-Zllvm','@')) for t in tail),'unexpected late flags')
    return tokens
def main(args):
    if args==['config']:config();return
    name,src,raw,effective,compiler,phase=args
    obj,source=Path(name),Path(src)
    pending=Path(name+'.inputs.json');final=Path(name+'.kbuild.json')
    state=snapshot(obj,source,raw,effective,compiler)
    if phase=='begin':
        store(pending,state);return
    need(phase=='finish' and json.loads(pending.read_bytes())==state,'inputs changed while compiling')
    cmd=obj.with_name('.'+obj.name+'.cmd')
    state['argv']=check_command(cmd.read_text().splitlines()[0],obj,source,state)
    state.update(object_sha256=digest(obj),cmd_sha256=digest(cmd))
    store(final,state)
    need(json.loads(final.read_bytes())==state and digest(obj)==state['object_sha256'],'receipt readback')
    pending.unlink()
if __name__=='__main__':
    try:main(sys.argv[1:])
    except Exception as exc:raise SystemExit('HOLD · native Rust build gate · '+str(exc))
