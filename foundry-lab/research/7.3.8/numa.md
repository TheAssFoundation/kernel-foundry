# Node numbering and CPU announcements on x86

Linux 7.3.8 source review. The accompanying census enumerates source occurrences. Reachability below is analysis.

I found **seven setter calls, one clear call, and three runtime store sites**. The only explicit clear is guarded and precedes the fill. I found no supported way for the native first boot sequence below to announce a node of −1 after a valid node. This is a conditional source result. I did not observe a guest boot in this turn.

The relevant test is stronger than “find the writer which reset a CPU.” The static `current_node` in `arch/x86/kernel/smpboot.c:954–985` belongs to the announcement stream. Successive announcements can concern **different CPUs**. An untouched second slot would also be sufficient. The proof therefore needs both initial coverage of every announced slot and preservation of that coverage.

### Caller census

All paths in this table are relative to `arch/x86/`. The classification describes the calling function, including functions which also run when CPUs are brought online later. The last column concerns possible execution before `SYSTEM_RUNNING` in the source, subject to the stated conditions.

| Call site | Caller and operation | Class | Before running? |
| --- | --- | --- | --- |
| `mm/numa.c:196` | `numa_init` → `numa_clear_node(i)` | `__init` | Boot only, conditional on an existing non-sentinel mapping to an offline node. A slot already at −1 skips it. No observed execution claimed. |
| `mm/numa.c:100` | `numa_clear_node` → setter with `NUMA_NO_NODE` | Other, ordinary helper | Only through the preceding boot call in this tree. |
| `mm/numa.c:169` | `numa_init_array` → setter with round-robin online node | `__init` | Yes, for each missing entry in the initial range. |
| `mm/numa.c:320` | `init_cpu_to_node` → setter with APIC-derived node | `__init` | Yes. Missing APIC mapping skips the write, preserving the filled slot. |
| `kernel/cpu/amd.c:352` | `srat_detect_node` → setter for the executing CPU | Other, boot and hotplug | Yes, from AMD CPU identification. Uses APIC and LLC fallback with online-node checks and a nearby or first online node fallback. |
| `kernel/cpu/hygon.c:93` | `srat_detect_node` → setter for the executing CPU | Other, boot and hotplug | Yes, from Hygon CPU identification. Similar fallback, with `c->topo.llc_id`. |
| `kernel/cpu/intel.c:510` | `srat_detect_node` → setter for the executing CPU | Other, boot and hotplug | Yes. An unavailable or offline node falls back to `cpu_to_node(cpu)`. This relies on the earlier initialized copy. |
| `kernel/acpi/boot.c:779` | `acpi_map_cpu2node` → setter during `acpi_map_cpu` | ACPI hotplug | Conditionally reachable from the pre-running scan, after initial SMP startup. Requires an enabled processor without a registered device, a usable enumerated APIC slot and `nid != NUMA_NO_NODE`. Ordinary already-registered CPUs bypass it. |

The architecture-generic and LoongArch clear definitions, x86 prototypes, disabled-NUMA stubs and diagnostic string were counted separately from calls. The full archive yielded 33 matching lines in 11 files. A second scan of the extracted tree matched all 33 lines. The count covers literal tokens in the pinned tree and the traced x86 alias. It does not bound independent out-of-tree code.

### Writes and the early pointer

| x86 location | Store or transition | Class and time |
| --- | --- | --- |
| `mm/numa.c:73`, `include/asm/percpu.h:608–612` | Macro initializes the per-CPU template and each early array element to −1. The early pointer selects the array. | Other, static initialization before boot code. |
| `mm/numa.c:78–84` | The local pointer aliases the early array. `cpu_to_node_map[cpu] = node` is the store at line 82. | Other, early branch of the ordinary setter, before the switch. |
| `kernel/setup_percpu.c:164–193` | `setup_per_cpu_areas` copies early slots to `per_cpu(x86_cpu_to_node_map, cpu)` at 183–184 for every possible CPU. | `__init`, before CPU identification and SMP bring-up. |
| `mm/numa.c:93–95` | The permanent per-CPU store is followed by a separate generic NUMA-node update. | Other, shared by boot and hotplug. Can run before and after running state. |
| `kernel/setup_percpu.c:209` | Assigning NULL to the early pointer changes how future lookups resolve. No node value is cleared here. | `__init`, before running state. |

The APIC map is a separate array. `kernel/acpi/boot.c:805` invalidates the APIC association and does not directly reset a CPU-to-node slot. Generic `per_cpu(numa_node)` is also separate. See `include/linux/topology.h:90–109`, `init/main.c:878–889` and `arch/x86/kernel/cpu/common.c:2475–2485`.

### Order and limits of the conclusion

1. `init/main.c:1009–1020` calls architecture setup before the per-CPU copy. In `arch/x86/kernel/setup.c:1203`, `initmem_init` reaches `x86_numa_init` through `arch/x86/mm/init_64.c:828–831`. Successful node registration precedes the conditional clear at 196 and fill at 198 in `arch/x86/mm/numa.c`. This argument requires a successful NUMA setup and a nonempty online-node mask. An empty mask has different semantics for `first_node`.
2. After the fill, command-line limits can reduce the CPU count. Topology caps the allowed count to the earlier limit on the SMP path, defines possible slots in that range, then runs the guarded APIC update. See `arch/x86/kernel/setup.c:1235,1247–1249`, `arch/x86/kernel/cpu/topology.c:419–433,452–489,527–550` and `kernel/smp.c:1107–1110`. The per-CPU copy covers this set. CPU bring-up checks possible and present membership. Thus I found no unfilled second slot on this path.
3. The boot CPU can run its vendor hook before other CPUs start. For each new application processor, the native path calls `announce_cpu` at `smpboot.c:1039` before the wake methods at 1065–1073. The secondary executes `ap_starting` and `identify_secondary_cpu` after it starts. Vendor hooks select the executing CPU. Parallel bring-up does not turn one CPU’s own vendor callback into a pre-announcement write to the next CPU’s slot. See `smpboot.c:169–190,229–280,1081–1123`, `kernel/cpu.c:1681–1707,1848–1881,2105–2108` and `arch/x86/kernel/cpu/common.c:2062–2064,2161–2189,2589–2594`.
4. `init/main.c:1667,1675` runs SMP initialization before basic setup and initcalls. `SYSTEM_RUNNING` is assigned later at line 1583 after the call returns. Generic CPU registration normally covers present CPUs before the ACPI scan. The hot-add branch requires a missing device and successful mapping. See `drivers/base/init.c:42`, `drivers/base/cpu.c:580–592`, `drivers/acpi/bus.c:1499,1510`, `drivers/acpi/scan.c:2903,2946`, `drivers/acpi/acpi_processor.c:227–239,369–372,419–441` and x86 `kernel/acpi/boot.c:771–806`. No execution of that conditional branch is inferred from a configuration flag.
5. The diagnostic configuration `034e36f0…` enables SMP, NUMA, 64 CPU slots, the three vendor paths, ACPI CPU hotplug and parallel bring-up. Debug per-CPU maps are off. In the debug branch an impossible CPU can yield −1. With NUMA off, the ordinary early helper returns zero. The local tiny config `9f78e35a…` has SMP off and a single CPU. WIDTH sweeps cannot establish SMP reachability. No general proof is claimed for invalid topology, failed initialization, modified kernels or other startup mechanisms.
