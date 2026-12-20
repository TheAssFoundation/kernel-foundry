import sys,subprocess,json,pathlib,hashlib,gzip,re
tree,d=map(pathlib.Path,sys.argv[1:]); h=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
seen=set()
with gzip.open(d/'linked.jsonl.gz','xt',compresslevel=3) as f:
 for archive in ('vmlinux.a','arch/x86/lib/lib.a','final'):
  for name in (subprocess.check_output(['ar','t',archive],cwd=tree,text=True).splitlines() if archive!='final' else ['vmlinux']):
   path=(tree/name).resolve();obj=str(path.relative_to(tree))
   if obj in seen:continue
   seen.add(obj);cmd=path.with_name('.'+path.name+'.cmd');text=cmd.read_text() if cmd.exists() else ''
   if name.endswith('.pi.o'):text+='\n'+cmd.with_name(cmd.name.replace('.pi.o.cmd','.o.cmd')).read_text()
   mapping=[line for line in text.splitlines() if line.startswith('source_') or (name.endswith('.pi.o') and 'objcopy --prefix-symbols' in line)]
   symbols=subprocess.check_output(['readelf','-WSs',str(path)],text=True).splitlines()
   f.write(json.dumps([archive,obj,mapping,[s for s in symbols if ' FUNC ' in s or re.match(r'^\s*\[\s*\d+\]',s)]])+'\n')
print('Captured',len(seen),'records')
