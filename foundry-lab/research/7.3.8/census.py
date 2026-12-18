"""Usage: python3 -B census.py /path/to/linux-7.3.8.tar.xz [/path/to/extracted/tree]"""
import sys,tarfile,re,hashlib
from pathlib import Path
if not __debug__:raise SystemExit('Do not use -O')
arc=Path(sys.argv[1]);tree=Path(sys.argv[2]) if len(sys.argv)>2 else None
with arc.open('rb') as f: digest=hashlib.file_digest(f,'sha256').hexdigest()
assert digest=='92e118f37ec9971bb20f91144cc5907fac4af7899f60109681ce2462e0e22eec'
print('input',arc.name,digest,flush=True)
files=links=hits=0
by_path=set(); extras=set()
strings=[b'numa_set_node',b'numa_clear_node',b'x86_cpu_to_node_map']
with tarfile.open(arc,'r|xz',bufsize=512*1024) as t:
 for m in t:
    if not m.isfile():
        links+=int(m.issym() or m.islnk())
        continue
    files+=1
    assert m.name.startswith('linux-7.3.8/')
    path=m.name.split('/',1)[1]; buf=t.extractfile(m).read()
    if path in ('arch/x86/include/asm/percpu.h','include/linux/percpu-defs.h','arch/x86/include/asm/topology.h','arch/x86/mm/numa.c','arch/x86/kernel/smpboot.c','arch/x86/kernel/acpi/boot.c','arch/x86/kernel/cpu/common.c','arch/x86/kernel/cpu/amd.c','arch/x86/kernel/cpu/hygon.c','arch/x86/kernel/cpu/intel.c','arch/x86/kernel/setup_percpu.c','arch/x86/kernel/setup.c','arch/x86/kernel/cpu/topology.c','arch/x86/kernel/cpu/topology_common.c','arch/x86/kernel/smp.c','arch/x86/kernel/cpu/apic.c','arch/x86/kernel/apic/apic.c','arch/x86/kernel/acpi/srat.c','arch/x86/xen/smp_pv.c','arch/x86/xen/smp_hvm.c','arch/x86/kernel/Makefile','kernel/cpu.c','init/main.c','kernel/smp.c','drivers/acpi/processor_core.c','drivers/acpi/processor_driver.c','drivers/acpi/scan.c','drivers/acpi/acpi_processor.c','drivers/acpi/numa/srat.c','drivers/base/cpu.c','include/linux/numa.h','include/linux/nodemask.h','include/linux/init.h','include/linux/cpu.h','include/linux/kernel.h','include/linux/percpu.h','arch/x86/include/asm/numa.h','include/linux/topology.h','arch/x86/mm/numa_emulation.c','arch/x86/kernel/alternative.c','arch/x86/include/asm/smp.h','include/asm-generic/numa.h','drivers/base/node.c','arch/x86/mm/amdtopology.c','drivers/acpi/bus.c','arch/x86/kernel/acpi/processor.c','arch/x86/kernel/smpboot.h','arch/x86/kernel/cpu/cacheinfo.c','arch/x86/kernel/early-quirks.c','drivers/base/topology.c','arch/x86/Kconfig','arch/x86/kernel/cpu/microcode/core.c','arch/x86/kernel/cpu/mtrr/main.c','arch/x86/include/asm/processor.h','arch/x86/kernel/head64.c','kernel/sched/topology.c'):
        extras.add(path)
    if any(x in buf for x in strings):
        assert path not in by_path
        by_path.add(path)
        for i,l in enumerate(buf.split(b'\n'),1):
            if any(x in l for x in strings):
                print(f'{path}:{i}:{l.decode(errors="replace")}')
                hits+=1
    if path in extras|by_path:
        if tree:assert (tree/path).read_bytes()==buf,path
        print('sha256',path,hashlib.sha256(buf).hexdigest())
print('regular',files,'links',links,'substring hits',hits,'hit files',len(by_path),'pinned files',len(extras|by_path))
assert files==96006 and links==102
