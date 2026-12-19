"""Distinguish a repeated failed build from a different stage with the same pilot."""
from pathlib import Path
from host import BASE, STORE, HOME, sha
from turn_packet import ledger_receipt, need
import forge_build as kit

def environment():
    # Record only a digest, never a user path. A changed toolchain or a replaced
    # archive can fix the same recipe. Avoid volatile inputs like free memory.
    tc=kit.toolchain()
    paths=[Path('/usr/bin')/name for name in
           ('clang','gcc','ld','make','objcopy','podman','python3','bindgen','bison','flex','rustc')]
    paths.extend([HOME/'.cargo/bin/bindgen',HOME/'.local/bin/bindgen',kit.inputs()])
    if tc:paths.extend([tc/'bin/rustc',tc/'lib/rustlib/src/rust/library/core/src/lib.rs'])
    def identity(p):
        if p is None:return None
        try:s=p.stat()
        except OSError:return None
        return (s.st_dev,s.st_ino,s.st_size,s.st_mtime_ns)
    return kit.hashval([kit.PIN,sha(BASE/'src/forge_build.py'),*[identity(p) for p in paths]])

def fingerprint(audit):
    return kit.hashval({key:audit.get(key) for key in ('stage','action','helper','inputs','environment','previous')})

# The exact messages below were produced by 1.1 before the builder launch.
# Never classify a compiler failure by substring or ignore a failed audit.
EARLY={'Need at least 8 GiB free inside the half-host limit','Need 2 GiB free for evidence',
       'Waiting for desktop memory headroom','Host affinity changed','Host budget changed'}
def transient(a):
    if 'failure_kind' in a:return a['failure_kind'] in ('unavailable','receipt')
    detail=a.get('summary','').partition('Build held · ')[2].partition(' · possible overlap')[0]
    return not a.get('log') and (detail in EARLY or detail.startswith('Build needs '))

class Repeat(ValueError):
    def __init__(self,seq,old):
        self.key=(seq,fingerprint(old))
        hint="A maintainer must change the pilot for a source fix. " if old['action']=='native' else ""
        super().__init__(f"Ledger #{seq} already blocked this {old['action']} build. {hint}Change inputs or choose Retry once. No new build or ledger row.")

def latest_failure(rows,blocking=False):
    for row in reversed(rows):
        if row.get('state') not in ('BLOCKED','REPORTED'):continue
        doc=ledger_receipt(STORE/'KernelFoundryTesting',row)
        if not doc:continue
        a=doc['cycle']
        if a['status']=='linked':break
        if a['status']=='blocked' and not (blocking and transient(a)):return row['seq'],a
    return None

def compare(rows,audit,permission=None):
    last=latest_failure(rows,blocking=True)
    if not last:return
    seq,old=last
    if 'environment' in old:
        same=fingerprint(old)==fingerprint(audit)
    else:
        # A v1 receipt omitted tool identity. Do not infer a toolchain change.
        same=all(old.get(k)==audit.get(k) for k in ('stage','action','inputs','previous'))
    if same:
        error=Repeat(seq,old)
        if permission!=error.key:raise error
