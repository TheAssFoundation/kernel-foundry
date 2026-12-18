"""Deterministic newc archive helper. No mounting or elevated privileges."""
from pathlib import Path
import io,stat
def cpio(files):
    out=io.BytesIO()
    entries={k:(b'',stat.S_IFDIR | (0o1777 if k=='tmp' else 0o755),0) for k in ['dev','proc','sys','tmp','run','etc','bin']}
    for k,number in [('console',0x501),('null',0x103)]:
        entries['dev/'+k]=(b'',stat.S_IFCHR|0o600,number)
    for key,content in files.items():
        key=key.lstrip('/')
        assert '..' not in key.split('/')
        for p in Path(key).parents:
            if str(p)!='.':entries.setdefault(str(p),(b'',stat.S_IFDIR|0o755,0))
        entries[key]=(content,stat.S_IFREG|0o555,0) if type(content)==bytes else content
    for i,name in enumerate([*sorted(entries),'TRAILER!!!'],1):
        data,mode,dev=entries.get(name,(b'',0,0))
        n=name.encode()+b'\0'
        fields=[i,mode,0,0,2 if stat.S_ISDIR(mode) else 1,0,len(data),0,0,dev>>8,dev&255,len(n),0]
        out.write(b'070701'+''.join('%08x'%v for v in fields).encode()+n)
        out.write(bytes(-out.tell()%4));out.write(data);out.write(bytes(-out.tell()%4))
    out.write(bytes(-out.tell()%512))
    return out.getvalue()
