"""Exact schemas for native build evidence. No implicit bool/number conversions."""
import json
import re

DIGEST = re.compile(r'[0-9a-f]{64}')
ADDRESS = re.compile(r'0x[0-9a-f]{1,16}')
POSITIVE = lambda n: type(n) is int and n > 0
COUNT = lambda n: type(n) is int and n >= 0
STRINGS = [str]
OBJECT = dict(name=str, size=POSITIVE, original_sha256=DIGEST, relocations=[(COUNT,str,str)])
LINKED = dict(OBJECT, address=ADDRESS, linked_sha256=DIGEST)
BASE = dict(arm=str, config=DIGEST, flags=STRINGS)
PRELINK = dict(BASE, objects=[OBJECT])
ARM = dict(BASE, vmlinux=DIGEST, image=DIGEST, probe=DIGEST, members=POSITIVE,
           archives={str:COUNT}, compiled=STRINGS, rust=[LINKED])
MANIFEST = dict(arms={a:ARM for a in ('reference','candidate','corrected')},
                stage=int, trials=int, promotion=str)
KBUILD = dict(version=int, config_sha256=DIGEST, files={str:DIGEST}, compiler=str,
              rustc=str, compiler_sha256=DIGEST, KBUILD_RUSTFLAGS=STRINGS, rust_flags=STRINGS,
              argv=STRINGS, object_sha256=DIGEST, cmd_sha256=DIGEST)
COMPILER = dict(source_sha256=DIGEST, binary_sha256=DIGEST, rustc_sha256=DIGEST, compile_ms=COUNT)

def pair(linked):
    return dict(exports=STRINGS, undefined=STRINGS, functions=[LINKED if linked else OBJECT],
                object_sha256=DIGEST)

def validate(x,spec,path):
    if isinstance(spec,type):
        ok=type(x) is spec
    elif isinstance(spec,re.Pattern):
        ok=type(x) is str and spec.fullmatch(x)
    elif callable(spec):
        ok=spec(x)
    elif isinstance(spec,dict) and type(x) is dict:
        if str in spec:
            if not x:raise ValueError(path+' empty mapping')
            for k,v in x.items():
                validate(v,spec[str],path+'.'+k)
        else:
            for k,field in spec.items():
                if k not in x:raise ValueError(path+'.'+k+' missing')
                validate(x[k],field,path+'.'+k)
            for k in x.keys()-spec.keys():raise ValueError(path+'.'+k+' unexpected')
        return
    elif isinstance(spec,(list,tuple)) and type(x) is list:
        if isinstance(spec,tuple) and len(x)!=len(spec):raise ValueError(path+' wrong length')
        for i,v in enumerate(x):
            validate(v,spec[0] if isinstance(spec,list) else spec[i],f'{path}[{i}]')
        return
    else:
        ok=False
    if not ok:raise ValueError(path+' wrong type or value')

def read(path,spec):
    def unique(items):
        result={}
        for key,value in items:
            if key in result:raise ValueError('duplicate key '+key)
            result[key]=value
        return result
    try:
        item=json.loads(path.read_bytes(),object_pairs_hook=unique)
    except (ValueError,RecursionError) as exc:
        raise ValueError(path.name+' invalid JSON '+str(exc)[:120]) from exc
    validate(item,spec,path.name)
    if spec is KBUILD:
        if item['version']!=2:raise ValueError(path.name+'.version unsupported')
        for k in ('argv','KBUILD_RUSTFLAGS','rust_flags','rustc','compiler'):
            if not item[k]:raise ValueError(path.name+'.'+k+' empty')
    return item

def agree(actual,expected,path):
    """Find the first different field, without dumping commands into the console."""
    if type(actual) is type(expected):
        if isinstance(actual,dict):
            for k in sorted(actual.keys()|expected.keys()):
                if k not in actual or k not in expected:raise ValueError(path+'.'+k+' differs')
                agree(actual[k],expected[k],path+'.'+k)
            return
        if isinstance(actual,list) and len(actual)==len(expected):
            for i,(a,b) in enumerate(zip(actual,expected)):agree(a,b,f'{path}[{i}]')
            return
        if actual==expected:return
    raise ValueError(path+' differs')
