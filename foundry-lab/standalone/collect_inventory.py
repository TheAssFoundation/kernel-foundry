"""Preserve Kbuild mappings and ELF symbols without saving kernel objects."""
import gzip, hashlib, json, re, subprocess, sys
from pathlib import Path

tree, dest = map(Path, sys.argv[1:3])
result = json.loads((dest/'active.json').read_text())['result']
for path, expected in [(tree/'.config', result['config']),
                       (tree/'arch/x86/boot/bzImage', result['images']['reference']),
                       (tree.parent/'out/rustc.txt', result['reader']['rustc_sha256']),
                       (tree/'vmlinux', sys.argv[3])]:
    if hashlib.sha256(path.read_bytes()).hexdigest() != expected:
        raise ValueError('Reference mismatch in '+path.name)
seen = set()
with gzip.open(dest/'linked.jsonl.gz', 'xt', compresslevel=3) as output:
    for archive in ('vmlinux.a', 'arch/x86/lib/lib.a', 'final'):
        names = ['vmlinux'] if archive=='final' else subprocess.check_output(
            ['ar','t',archive],cwd=tree,text=True).splitlines()
        for name in names:
            path = (tree/name).resolve()
            obj = str(path.relative_to(tree.resolve()))
            if obj in seen:
                continue
            seen.add(obj)
            cmd = path.with_name('.'+path.name+'.cmd')
            text = cmd.read_text() if cmd.exists() else ''
            if name.endswith('.pi.o'):
                text += '\n'+cmd.with_name(cmd.name.replace('.pi.o.cmd','.o.cmd')).read_text()
            mapping = [line for line in text.splitlines() if line.startswith('source_') or
                       (name.endswith('.pi.o') and 'objcopy --prefix-symbols' in line)]
            rows = subprocess.check_output(['readelf','-WSs',str(path)],text=True).splitlines()
            symbols = [s for s in rows if ' FUNC ' in s or re.match(r'^\s*\[\s*\d+\]',s)]
            output.write(json.dumps([archive,obj,mapping,symbols])+'\n')
