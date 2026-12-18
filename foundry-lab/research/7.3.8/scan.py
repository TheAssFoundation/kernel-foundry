#!/usr/bin/env python3
"""Read the pinned upstream Linux archive directly. No extraction or builds."""
import pathlib, hashlib, re, sys, tarfile
archive=pathlib.Path(sys.argv[1])
base=pathlib.Path(sys.argv[2]) if len(sys.argv)>2 else None
with archive.open('rb') as f:
    h=hashlib.file_digest(f,'sha256').hexdigest()
    if h!='92e118f37ec9971bb20f91144cc5907fac4af7899f60109681ce2462e0e22eec': raise SystemExit('unexpected source digest')
    print('archive',h,flush=True)
    f.seek(0)
    files=syms=hits=0
    with tarfile.open(fileobj=f, mode='r|xz',bufsize=256*1024) as t:
        for info in t:
            if not info.isfile():
                syms+=int(info.issym() or info.islnk())
                continue
            files+=1
            stream=t.extractfile(info)
            raw=stream.read()
            if b'num_digits' not in raw:continue
            lines=raw.split(b'\n')
            matches=[(n,s) for n,s in enumerate(lines,1) if re.search(rb'\bnum_digits\b',s)]
            if not matches: continue
            sha=hashlib.sha256(raw).hexdigest()
            path=info.name.removeprefix('linux-7.3.8/')
            if base is not None and (base/path).read_bytes()!=raw: raise SystemExit('tree mismatch '+path)
            print(sha,path,flush=True)
            for n,s in matches:
                print(str(n).rjust(6),s.decode('utf8','backslashreplace')[:400])
                hits+=1
    print('regular files',files,'links',syms,'lines with exact token',hits)
