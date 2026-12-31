# SPDX-License-Identifier: GPL-2.0-only
"""Fact cards: what a kernel function does that its signature does not say, each answer with the line that proves it.

A wrong translation is mostly a guess where a fact was missing (0.6.0). The census says what a function is made of; this
says how it behaves towards its callers: may it sleep, which locks it takes and expects, what each returned value means,
what it changes, what it depends on besides its arguments (time, the processor, the running task, hardware), which
configuration options shape it, and which constructs on which lines are known to trip a translator. One card per
function of the corpus, made without a model:

    anvil/bin/anvil facts build            every function of the corpus -> out/anvil/corpus/<name>/facts.jsonl.zst
    anvil/bin/anvil facts show KEY         one card, as the translator sees it
    anvil/bin/anvil facts stats            how many answers are proven, how many unknown, by kind
    anvil/bin/anvil facts trial N          N set-aside functions through the free step again, with `+facts`; what moved, and why not the rest
    anvil/bin/anvil facts tests N          N stored translations judged on today's tests and on tests with `+facts`, side by side
    anvil/bin/anvil facts lint             stored translations against their cards: what the trap checks would refuse

Rules (the owner's, 30 December 2026):

  * An answer needs a proof: a file and a line of this build. Three sources, named with every answer: `code` (the
    function itself, read by the compiler's parser and from its text as written), `doc` (its kernel-doc comment, which
    can be stale: a comment that names another function or parameters the function does not have is marked so) and
    `callers` (what the functions that call it do with its result).
  * No proof is UNKNOWN, written down as unknown with the reason. Nothing is filled in from memory. An unknown answer
    changes no verdict: the original C stays the only judge (anvil/PHASE6.md). It tells the translator to assume nothing.
  * The notes on kernel interfaces (NOTES below: "copy_from_user returns the bytes NOT copied") are written by hand.
    They point at the line that uses the interface and, where this build's source has it, at its definition; the code
    as preprocessed wins over a note.

What a card is used for: the translator's request and folder (translate.py). Two more uses are built, measured and
left switched off (evidence/anvil-facts/results.txt): stand-ins for functions of other files that answer only what the
function's own code can return (oracle.py, the contracts `+facts`, ANVIL_FACTS=last or first), and trap checks that
read a translation without running it (lint, below; the checker refuses on them with ANVIL_TRAPS=1).

Written with AI assistance (Claude)."""
import bisect, json, os, posixpath, re
from pathlib import Path

VERSION = 1       # of the cards: a corpus whose cards were made by another version is made again by `facts build`
FILE = 'facts.jsonl.zst'      # every card, one line each: for the main process and the command line
RULES = 'facts-rules.json'    # only what a stand-in may answer, by function name: all a helper process that makes inputs needs
RETS = 'facts-rets.json'      # how many bits each function returns, by name: what a declaration in the Rust is held against
TRAPS = 'facts-traps.json'    # only what the trap checks read, by key: all a helper process that judges needs

# ---- the tables: names as the kernel's developers write them ------------------------------------------------------
# name -> (kind, 'take' | 'release' | 'try', sleeps while waiting, makes the code after it atomic)
LOCKS = {}


def _locks(kind, takes, releases, tries=(), sleeps=False, atomic=False):
    for n in takes:
        LOCKS[n] = (kind, 'take', sleeps, atomic)
    for n in releases:
        LOCKS[n] = (kind, 'release', False, atomic)
    for n in tries:
        LOCKS[n] = (kind, 'try', False, atomic)


_locks('spinlock', ['spin_lock', 'spin_lock_irq', 'spin_lock_irqsave', 'spin_lock_bh', 'spin_lock_nested', 'spin_lock_irqsave_nested', 'raw_spin_lock', 'raw_spin_lock_irq',
                    'raw_spin_lock_irqsave', 'raw_spin_lock_bh', 'raw_spin_lock_nested', 'task_lock', 'arch_spin_lock'],
       ['spin_unlock', 'spin_unlock_irq', 'spin_unlock_irqrestore', 'spin_unlock_bh', 'raw_spin_unlock', 'raw_spin_unlock_irq', 'raw_spin_unlock_irqrestore',
        'raw_spin_unlock_bh', 'task_unlock', 'arch_spin_unlock'],
       ['spin_trylock', 'spin_trylock_irq', 'spin_trylock_irqsave', 'spin_trylock_bh', 'raw_spin_trylock', 'raw_spin_trylock_irqsave', 'arch_spin_trylock'], atomic=True)
_locks('rwlock', ['read_lock', 'read_lock_irq', 'read_lock_irqsave', 'read_lock_bh', 'write_lock', 'write_lock_irq', 'write_lock_irqsave', 'write_lock_bh'],
       ['read_unlock', 'read_unlock_irq', 'read_unlock_irqrestore', 'read_unlock_bh', 'write_unlock', 'write_unlock_irq', 'write_unlock_irqrestore', 'write_unlock_bh'],
       ['read_trylock', 'write_trylock'], atomic=True)
_locks('mutex', ['mutex_lock', 'mutex_lock_nested', 'mutex_lock_interruptible', 'mutex_lock_killable', 'mutex_lock_io', 'rtnl_lock', 'console_lock', 'device_lock',
                 'inode_lock', 'inode_lock_nested', 'inode_lock_shared', 'cpus_read_lock', 'cpus_write_lock', 'lock_sock'],
       ['mutex_unlock', 'rtnl_unlock', 'console_unlock', 'device_unlock', 'inode_unlock', 'inode_unlock_shared', 'cpus_read_unlock', 'cpus_write_unlock', 'release_sock'],
       ['mutex_trylock', 'rtnl_trylock', 'console_trylock', 'device_trylock', 'inode_trylock'], sleeps=True)
_locks('rwsem', ['down_read', 'down_write', 'down_read_killable', 'down_write_killable', 'down_read_interruptible', 'down_read_nested', 'down_write_nested',
                 'mmap_read_lock', 'mmap_write_lock', 'mmap_read_lock_killable', 'mmap_write_lock_killable', 'percpu_down_read', 'percpu_down_write'],
       ['up_read', 'up_write', 'mmap_read_unlock', 'mmap_write_unlock', 'percpu_up_read', 'percpu_up_write'],
       ['down_read_trylock', 'down_write_trylock', 'mmap_read_trylock', 'mmap_write_trylock'], sleeps=True)
_locks('semaphore', ['down', 'down_interruptible', 'down_killable', 'down_timeout'], ['up'], ['down_trylock'], sleeps=True)
_locks('page lock', ['lock_page', 'folio_lock', 'folio_lock_killable'], ['unlock_page', 'folio_unlock'], ['trylock_page', 'folio_trylock'], sleeps=True)
_locks('RCU read side', ['rcu_read_lock', 'rcu_read_lock_bh', 'rcu_read_lock_sched', 'rcu_read_lock_sched_notrace'],
       ['rcu_read_unlock', 'rcu_read_unlock_bh', 'rcu_read_unlock_sched', 'rcu_read_unlock_sched_notrace'], atomic=True)
_locks('SRCU read side', ['srcu_read_lock'], ['srcu_read_unlock'])
_locks('interrupts off', ['local_irq_disable', 'local_irq_save', 'raw_local_irq_disable', 'raw_local_irq_save'],
       ['local_irq_enable', 'local_irq_restore', 'raw_local_irq_enable', 'raw_local_irq_restore'], atomic=True)
_locks('bottom halves off', ['local_bh_disable'], ['local_bh_enable'], atomic=True)
_locks('preemption off', ['preempt_disable', 'preempt_disable_notrace', 'get_cpu', 'migrate_disable'],
       ['preempt_enable', 'preempt_enable_notrace', 'preempt_enable_no_resched', 'put_cpu', 'migrate_enable'], atomic=True)
_locks('sequence lock (writer)', ['write_seqlock', 'write_seqlock_irq', 'write_seqlock_irqsave', 'write_seqlock_bh', 'write_seqcount_begin', 'raw_write_seqcount_begin'],
       ['write_sequnlock', 'write_sequnlock_irq', 'write_sequnlock_irqrestore', 'write_sequnlock_bh', 'write_seqcount_end', 'raw_write_seqcount_end'], atomic=True)
_locks('bit lock', ['bit_spin_lock'], ['bit_spin_unlock'], ['bit_spin_trylock'], atomic=True)
_locks('local lock', ['local_lock', 'local_lock_irq', 'local_lock_irqsave'], ['local_unlock', 'local_unlock_irq', 'local_unlock_irqrestore'], atomic=True)

# Calls after which the function may have slept. A sleeping lock is one too (LOCKS, `sleeps`).
SLEEPS = {n: w for names, w in (
    (('might_sleep', '__might_sleep', 'might_fault'), 'the function says itself that it may sleep'),
    (('might_sleep_if',), 'may sleep when its condition holds'),
    (('schedule', 'schedule_timeout', 'schedule_timeout_interruptible', 'schedule_timeout_killable', 'schedule_timeout_uninterruptible', 'schedule_timeout_idle',
      'io_schedule', 'io_schedule_timeout', 'schedule_hrtimeout', 'schedule_hrtimeout_range', 'yield', 'cond_resched', '__cond_resched', 'cond_resched_lock'), 'gives the processor away'),
    (('msleep', 'msleep_interruptible', 'ssleep', 'usleep_range', 'usleep_range_state', 'fsleep'), 'sleeps for a time'),
    (('wait_event', 'wait_event_timeout', 'wait_event_interruptible', 'wait_event_interruptible_timeout', 'wait_event_killable', 'wait_event_killable_timeout',
      'wait_event_idle', 'wait_event_freezable', 'wait_event_lock_irq', 'wait_event_interruptible_lock_irq', 'wait_event_cmd', 'wait_var_event', 'wait_on_bit',
      'wait_on_bit_io', 'wait_on_bit_lock', 'wait_woken', 'wait_for_completion', 'wait_for_completion_timeout', 'wait_for_completion_interruptible',
      'wait_for_completion_interruptible_timeout', 'wait_for_completion_killable', 'wait_for_completion_killable_timeout', 'wait_for_completion_io'), 'waits for an event'),
    (('synchronize_rcu', 'synchronize_rcu_expedited', 'synchronize_srcu', 'synchronize_net', 'rcu_barrier', 'synchronize_irq'), 'waits for readers or handlers to finish'),
    (('flush_work', 'flush_workqueue', 'flush_delayed_work', 'cancel_work_sync', 'cancel_delayed_work_sync', 'flush_scheduled_work', 'drain_workqueue', 'kthread_stop',
      'kthread_park', 'destroy_workqueue'), 'waits for other work to finish'),
    (('copy_from_user', 'copy_to_user', '_copy_from_user', '_copy_to_user', 'get_user', 'put_user', 'strncpy_from_user', 'strnlen_user', 'clear_user', 'copy_struct_from_user',
      'memdup_user', 'memdup_user_nul', 'strndup_user', 'vmemdup_user', 'copy_from_iter', 'copy_to_iter', 'import_iovec'), 'touches user memory, which may have to be paged in'),
    (('vmalloc', 'vzalloc', 'vmalloc_user', 'vmalloc_node', 'kvmalloc', 'kvzalloc', 'kvmalloc_array', 'kvcalloc', 'vmap'), 'allocates memory in a way that may wait'),
) for n in names}
SLEEPS_GFP = ('GFP_KERNEL', 'GFP_KERNEL_ACCOUNT', 'GFP_NOFS', 'GFP_NOIO', 'GFP_USER', 'GFP_HIGHUSER', 'GFP_HIGHUSER_MOVABLE', 'GFP_TRANSHUGE', '__GFP_DIRECT_RECLAIM')
NO_SLEEP_GFP = ('GFP_ATOMIC', 'GFP_NOWAIT')

# What the function says about the state its caller must be in.
ASSERTS = {n: w for names, w in (
    (('lockdep_assert_held', 'lockdep_assert_held_write', 'lockdep_assert_held_read', 'lockdep_assert_held_once', 'assert_spin_locked', 'assert_raw_spin_locked',
      'rwsem_assert_held', 'rwsem_assert_held_write', 'mmap_assert_locked', 'mmap_assert_write_locked', 'ASSERT_RTNL', 'lockdep_assert_wiphy', 'device_lock_assert'), 'the caller holds this lock'),
    (('lockdep_assert_not_held',), 'the caller does not hold this lock'),
    (('lockdep_assert_irqs_disabled', 'lockdep_assert_in_irq', 'lockdep_assert_in_softirq'), 'called with interrupts off or from an interrupt'),
    (('lockdep_assert_irqs_enabled',), 'called with interrupts on'),
    (('lockdep_assert_preemption_disabled', 'lockdep_assert_preemption_enabled', 'lockdep_assert_cpus_held'), 'the caller controls preemption or the list of processors'),
    (('lockdep_assert_in_rcu_read_lock', 'lockdep_assert_in_rcu_reader', 'RCU_LOCKDEP_WARN', 'rcu_read_lock_held', 'rcu_read_lock_bh_held', 'rcu_read_lock_sched_held',
      'rcu_read_lock_any_held'), 'called inside an RCU read side'),
    (('__must_hold', '__acquires', '__releases', '__acquires_shared', '__releases_shared', '__must_hold_shared', '__cond_acquires', '__no_context_analysis'),
     'annotation in the declaration: the lock it expects, takes or gives back'),
    (('in_interrupt', 'in_hardirq', 'in_softirq', 'in_serving_softirq', 'in_nmi', 'in_task', 'in_atomic', 'irqs_disabled', 'preemptible', 'in_irq'), 'reads which context it was called in'),
) for n in names}

# What the function depends on besides its arguments and the memory it is handed. name -> kind
NONDET = {n: k for names, k in (
    (('jiffies', 'jiffies_64', 'get_jiffies_64', 'ktime_get', 'ktime_get_ns', 'ktime_get_real', 'ktime_get_real_ns', 'ktime_get_boottime', 'ktime_get_boottime_ns',
      'ktime_get_raw', 'ktime_get_raw_ns', 'ktime_get_coarse', 'ktime_get_seconds', 'ktime_get_real_seconds', 'ktime_get_ts64', 'ktime_get_real_ts64',
      'ktime_get_coarse_real_ts64', 'ktime_get_coarse_ts64', 'ktime_get_raw_ts64', 'ktime_get_mono_fast_ns', 'ktime_get_boot_fast_ns', 'sched_clock', 'local_clock',
      'cpu_clock', 'rdtsc', 'rdtsc_ordered', 'get_cycles', 'current_time', 'trace_clock', 'trace_clock_local', 'running_clock', 'random_get_entropy', 'nsecs_to_jiffies'), 'time'),
    (('get_random_bytes', 'get_random_u8', 'get_random_u16', 'get_random_u32', 'get_random_u64', 'get_random_long', 'get_random_u32_below', 'get_random_u32_above',
      'get_random_u32_inclusive', 'get_random_bytes_arch', 'prandom_u32_state', 'prandom_bytes_state', 'prandom_u32', 'rdrand_long', 'rdrand_int', 'rdseed_long',
      'rdseed_int', 'arch_get_random_longs', 'arch_get_random_seed_longs', 'get_random_int', 'wait_for_random_bytes', 'add_device_randomness'), 'randomness'),
    (('smp_processor_id', 'raw_smp_processor_id', 'debug_smp_processor_id', 'get_cpu', 'this_cpu_ptr', 'this_cpu_read', 'this_cpu_write', 'this_cpu_add', 'this_cpu_sub',
      'this_cpu_inc', 'this_cpu_dec', 'this_cpu_xchg', 'this_cpu_cmpxchg', '__this_cpu_read', '__this_cpu_write', '__this_cpu_add', '__this_cpu_sub', '__this_cpu_inc',
      '__this_cpu_dec', 'raw_cpu_read', 'raw_cpu_write', 'raw_cpu_ptr', 'per_cpu', 'per_cpu_ptr', 'get_cpu_var', 'get_cpu_ptr', 'cpuid', 'cpuid_eax', 'cpuid_ebx',
      'cpuid_ecx', 'cpuid_edx', 'cpuid_count', 'native_cpuid', 'boot_cpu_has', 'cpu_has', 'cpu_feature_enabled', 'static_cpu_has', 'this_cpu_has', 'num_online_cpus',
      'num_possible_cpus', 'num_present_cpus', 'cpu_online', 'cpu_possible', 'cpu_present', 'nr_cpu_ids'), 'the processor it runs on'),
    (('current', 'get_current', 'current_cred', 'current_uid', 'current_gid', 'current_euid', 'current_fsuid', 'current_user_ns', 'current_thread_info', 'task_pid_nr',
      'task_tgid_nr', 'task_pid_vnr', 'task_tgid_vnr', 'signal_pending', 'fatal_signal_pending', 'need_resched', 'test_thread_flag', 'set_thread_flag',
      'clear_thread_flag', 'current_user', 'current_cred_xxx', 'in_compat_syscall', 'capable', 'ns_capable', 'file_ns_capable', 'has_capability'), 'the task that runs it'),
    (('inb', 'inw', 'inl', 'outb', 'outw', 'outl', 'inb_p', 'outb_p', 'insb', 'insw', 'insl', 'outsb', 'outsw', 'outsl', 'readb', 'readw', 'readl', 'readq', 'writeb',
      'writew', 'writel', 'writeq', '__raw_readb', '__raw_readw', '__raw_readl', '__raw_readq', '__raw_writeb', '__raw_writew', '__raw_writel', '__raw_writeq',
      'ioread8', 'ioread16', 'ioread32', 'ioread64', 'iowrite8', 'iowrite16', 'iowrite32', 'iowrite64', 'ioread16be', 'ioread32be', 'iowrite16be', 'iowrite32be',
      'memcpy_fromio', 'memcpy_toio', 'memset_io', 'rdmsr', 'rdmsrl', 'rdmsrq', 'wrmsr', 'wrmsrl', 'wrmsrq', 'rdmsr_safe', 'wrmsr_safe', 'rdmsrl_safe', 'wrmsrl_safe',
      'native_read_msr', 'native_write_msr', 'native_rdmsrq', 'native_wrmsrq', 'read_cr0', 'read_cr2', 'read_cr3', 'read_cr4', 'write_cr0', 'write_cr2', 'write_cr3',
      'write_cr4', '__read_cr3', 'native_read_cr2', 'native_read_cr3', 'native_write_cr3', '__native_read_cr3', 'cr4_read_shadow', 'apic_read', 'apic_write',
      'native_apic_mem_read', 'native_apic_mem_write', 'pci_read_config_byte', 'pci_read_config_word', 'pci_read_config_dword', 'pci_write_config_byte',
      'pci_write_config_word', 'pci_write_config_dword', 'clflush', 'clflushopt', 'wbinvd', 'halt', 'safe_halt', 'native_halt', 'native_safe_halt', 'cpu_relax',
      'serial_in', 'serial_out', 'serial_port_in', 'serial_port_out', 'CMOS_READ', 'CMOS_WRITE', 'rtc_cmos_read', 'rtc_cmos_write', 'io_delay', 'native_io_delay',
      'udelay', 'mdelay', 'ndelay', '__udelay', '__const_udelay', 'xgetbv', 'xsetbv', 'native_irq_disable', 'native_irq_enable', 'native_save_fl', 'native_restore_fl',
      'load_cr3', 'invlpg', '__flush_tlb_all', 'flush_tlb_all', 'native_load_gdt', 'native_load_idt', 'load_idt', 'load_gdt', 'swapgs', 'native_swapgs', 'stac', 'clac'), 'hardware'),
    (('virt_to_phys', 'phys_to_virt', '__pa', '__va', '__pa_symbol', '__pa_nodebug', 'virt_to_page', 'virt_to_pfn', 'pfn_to_page', 'page_to_pfn', 'page_to_phys',
      'phys_to_page', 'page_address', 'lowmem_page_address', 'virt_to_folio', 'virt_to_head_page', 'folio_address', 'pfn_to_kaddr', 'pfn_valid', 'pgd_offset',
      'pgd_offset_k', 'pgd_offset_pgd', 'p4d_offset', 'pud_offset', 'pmd_offset', 'pte_offset_kernel', 'pte_offset_map', 'pte_offset_map_lock', 'pmd_off', 'pmd_off_k',
      'pte_page', 'pmd_page', 'pud_page', 'pmd_page_vaddr', 'pud_pgtable', 'p4d_pgtable', 'pgd_page_vaddr', 'kmap', 'kmap_local_page', 'kmap_local_folio', 'kmap_atomic',
      'kunmap', 'kunmap_local', 'kunmap_atomic', 'fix_to_virt', 'virt_to_fix', 'set_fixmap', 'ioremap', 'ioremap_wc', 'ioremap_cache', 'ioremap_uc', 'early_ioremap',
      'early_memremap', 'memremap', 'iounmap', 'early_iounmap', 'vmalloc_to_page', 'is_vmalloc_addr', 'virt_addr_valid', 'hash_ptr', 'ptr_to_hashval', '__phys_addr',
      'slow_virt_to_phys', 'lookup_address', 'lookup_address_in_pgd', 'page_folio', 'folio_page', 'compound_head', 'nth_page', 'sg_page', 'sg_virt'),
     'where memory lies (addresses, page tables)'),
) for n in names}
BARE = ('jiffies', 'jiffies_64', 'current', 'nr_cpu_ids')        # these count without a following parenthesis

# Notes on kernel interfaces that a reader coming from C or Rust gets wrong. name -> (group, what it really does).
# Written by hand from the kernel's own documentation; `facts build` adds where this build defines each (see `defined`).
NOTES = {}


def _notes(group, text, *names):
    for n in names:
        NOTES[n] = (group, text)


_notes('user memory', 'returns the number of bytes that could NOT be copied: 0 is success, it is never a negative error number',
       'copy_to_user', '__copy_to_user', '_copy_to_user', 'clear_user', '__clear_user', '__copy_to_user_inatomic', 'copy_to_user_nofault_partial')
_notes('user memory', 'returns the number of bytes that could NOT be copied (0 is success, never a negative error number); the part of the destination that was not '
       'copied is filled with zeros', 'copy_from_user', '_copy_from_user')
_notes('user memory', 'returns the number of bytes that could NOT be copied (0 is success); unlike copy_from_user it does not zero the rest', '__copy_from_user', '__copy_from_user_inatomic')
_notes('user memory', 'returns 0 or -EFAULT (not a byte count)', 'copy_from_user_nofault', 'copy_to_user_nofault', 'copy_from_kernel_nofault', 'copy_to_kernel_nofault',
       'get_kernel_nofault', 'copy_struct_from_user')
_notes('user memory', 'returns 0 or -EFAULT; on a fault the variable read into is set to 0', 'get_user', '__get_user')
_notes('user memory', 'returns 0 or -EFAULT', 'put_user', '__put_user')
_notes('user memory', 'returns the length of the string without its NUL, or the count if no NUL was found within the count, or -EFAULT', 'strncpy_from_user')
_notes('user memory', 'returns the length INCLUDING the NUL; 0 on a fault; a value above the limit if no NUL was found', 'strnlen_user')
_notes('user memory', 'true if the range lies in user space; it does not say that the memory is there', 'access_ok')
_notes('user memory', 'returns an error pointer on failure, never NULL', 'memdup_user', 'memdup_user_nul', 'strndup_user', 'vmemdup_user', 'memdup_array_user')
_notes('error pointers', 'true when the pointer is one of the last 4095 addresses (an error number stored in a pointer). NULL is NOT an error here', 'IS_ERR')
_notes('error pointers', 'true for NULL and for an error pointer', 'IS_ERR_OR_NULL')
_notes('error pointers', 'the pointer value as a `long`: the negative error number if the pointer was an error pointer', 'PTR_ERR')
_notes('error pointers', 'the negative error number if the pointer is an error pointer, otherwise 0', 'PTR_ERR_OR_ZERO')
_notes('error pointers', 'an error number stored in a pointer: not NULL, and not to be followed', 'ERR_PTR', 'ERR_CAST')
_notes('error pointers', 'true when an `unsigned long` is one of the last 4095 values (an address or a negative error number in one variable)', 'IS_ERR_VALUE')
_notes('pointer arithmetic', 'computes the address of the structure that contains this member by subtracting the member\'s offset: the result is only a valid '
       'object if the pointer really points at that member', 'container_of', 'container_of_const', 'list_entry', 'hlist_entry', 'rb_entry', 'list_next_entry', 'list_prev_entry',
       'list_last_entry', 'hlist_entry_safe', 'rb_entry_safe', 'llist_entry')
_notes('pointer arithmetic', 'does not look whether the list is empty: on an empty list the result is computed from the list head itself and is no entry', 'list_first_entry')
_notes('pointer arithmetic', 'NULL when the list is empty', 'list_first_entry_or_null')
_notes('lists', 'adds right behind the head (the new entry becomes the first: a stack)', 'list_add', 'hlist_add_head')
_notes('lists', 'adds right before the head (the new entry becomes the last: a queue)', 'list_add_tail')
_notes('lists', 'unlinks the entry and writes the poison values LIST_POISON1 and LIST_POISON2 into its two pointers', 'list_del', 'hlist_del')
_notes('lists', 'the loop variable is computed with container_of also at the end, where it does not point to an entry; only the `_safe` forms survive removing the '
       'current entry', 'list_for_each_entry', 'list_for_each_entry_reverse', 'list_for_each_entry_continue', 'list_for_each_entry_from', 'hlist_for_each_entry',
       'list_for_each_entry_safe', 'list_for_each_entry_safe_reverse', 'hlist_for_each_entry_safe', 'list_for_each_entry_rcu', 'hlist_for_each_entry_rcu')
_notes('one access', 'exactly one access of the object\'s own size: it may not be repeated, merged with another or split (in Rust: read_volatile / write_volatile)',
       'READ_ONCE', 'WRITE_ONCE', 'READ_ONCE_NOCHECK', 'data_race')
_notes('division', 'divides its FIRST argument in place (it becomes the quotient) and returns the 32-bit remainder; the divisor is 32 bits', 'do_div')
_notes('division', 'returns the quotient and writes the remainder through the pointer', 'div_u64_rem', 'div_s64_rem', 'div64_u64_rem', 'div64_s64_rem')
_notes('division', 'rounds up by adding the divisor minus one first, which can wrap', 'DIV_ROUND_UP', 'DIV_ROUND_UP_ULL', 'DIV_ROUND_UP_SECTOR_T')
_notes('rounding', 'right only when the alignment is a power of two (it is done with a mask)', 'ALIGN', 'ALIGN_DOWN', 'PTR_ALIGN', 'PTR_ALIGN_DOWN', 'IS_ALIGNED', 'round_up', 'round_down')
_notes('text', 'returns the length the text WOULD have had, which can be larger than the buffer', 'snprintf', 'vsnprintf')
_notes('text', 'returns the number of characters really written, without the NUL (0 for a buffer of size 0)', 'scnprintf', 'vscnprintf')
_notes('text', 'returns the number of characters copied, or -E2BIG when the source was cut; the result always ends in a NUL', 'strscpy', 'strscpy_pad')
_notes('text', 'does not end the result with a NUL when the source is as long as the count; fills the rest with zeros when it is shorter', 'strncpy')
_notes('text', 'returns the total length it tried to make, which can be larger than the buffer', 'strlcat')
_notes('text', 'returns 0, -EINVAL (no number) or -ERANGE (too large); the result is written only on success', 'kstrtoint', 'kstrtouint', 'kstrtol', 'kstrtoul', 'kstrtoll',
       'kstrtoull', 'kstrtou8', 'kstrtos8', 'kstrtou16', 'kstrtos16', 'kstrtou32', 'kstrtos32', 'kstrtou64', 'kstrtos64', 'kstrtobool', 'kstrtoint_from_user',
       'kstrtouint_from_user', 'kstrtol_from_user', 'kstrtoul_from_user', 'kstrtoull_from_user', 'kstrtoll_from_user', 'kstrtobool_from_user', 'kstrtou8_from_user',
       'kstrtou16_from_user')
_notes('text', 'NULL when every byte has the value, otherwise a pointer to the first byte that differs', 'memchr_inv')
_notes('text', 'returns the number of characters written; the buffer must be a whole page', 'sysfs_emit', 'sysfs_emit_at')
_notes('bit numbers', 'counts from 1: the result for 0 is 0, for 1 it is 1', 'ffs', 'fls', 'fls64', 'fls_long')
_notes('bit numbers', 'counts from 0; the result for 0 is undefined', '__ffs', '__fls', '__ffs64', 'ffz')
_notes('bit numbers', 'returns the SIZE (the number of bits searched) when nothing is found, not -1', 'find_first_bit', 'find_next_bit', 'find_first_zero_bit',
       'find_next_zero_bit', 'find_last_bit', 'find_next_and_bit', 'find_first_and_bit', 'for_each_set_bit', 'for_each_clear_bit', 'cpumask_first', 'cpumask_next',
       'cpumask_first_zero', 'cpumask_next_zero', 'cpumask_any')
_notes('bit numbers', 'atomic; returns the OLD value of the bit. Bit n lies in the `unsigned long` number n / 64', 'test_and_set_bit', 'test_and_clear_bit', 'test_and_change_bit',
       '__test_and_set_bit', '__test_and_clear_bit', 'test_and_set_bit_lock')
_notes('bit numbers', 'bit n lies in the `unsigned long` number n / 64, counted from its lowest bit; the forms without two leading underscores are atomic', 'set_bit', 'clear_bit',
       'change_bit', '__set_bit', '__clear_bit', '__change_bit', 'test_bit', 'assign_bit', '__assign_bit')
_notes('bit numbers', 'sign-extends from the bit with that INDEX (counted from 0): index 7 for an 8-bit value', 'sign_extend32', 'sign_extend64')
_notes('bit numbers', 'an `unsigned long` 1 shifted; GENMASK(h, l) includes both ends', 'BIT', 'GENMASK', 'BIT_ULL', 'GENMASK_ULL')
_notes('bit numbers', 'shifts by the position of the lowest set bit of the mask', 'FIELD_GET', 'FIELD_PREP', 'FIELD_FIT', 'u32_get_bits', 'u32_encode_bits', 'u32p_replace_bits')
_notes('atomics', 'true when the value after the operation is 0', 'atomic_dec_and_test', 'atomic_sub_and_test', 'atomic_inc_and_test', 'atomic64_dec_and_test',
       'atomic_long_dec_and_test', 'atomic64_sub_and_test', 'atomic_long_sub_and_test')
_notes('atomics', 'adds unless the value is the one given; true if it added', 'atomic_add_unless', 'atomic_inc_not_zero', 'atomic64_add_unless', 'atomic64_inc_not_zero',
       'atomic_long_add_unless', 'atomic_long_inc_not_zero')
_notes('atomics', 'returns the value minus 1 whether or not it was stored; it is stored only if not negative', 'atomic_dec_if_positive', 'atomic64_dec_if_positive', 'atomic_long_dec_if_positive')
_notes('atomics', 'returns the OLD value: compare it with the expected one to see whether the exchange happened', 'cmpxchg', 'cmpxchg64', 'cmpxchg_local', 'atomic_cmpxchg',
       'atomic64_cmpxchg', 'atomic_long_cmpxchg', 'arch_cmpxchg', 'raw_cmpxchg', 'cmpxchg_acquire', 'cmpxchg_release', 'cmpxchg_relaxed', 'xchg', 'atomic_xchg', 'atomic64_xchg',
       'atomic_long_xchg', 'arch_xchg', 'atomic_fetch_add', 'atomic_fetch_sub', 'atomic_fetch_and', 'atomic_fetch_or', 'atomic_fetch_xor', 'atomic_fetch_inc', 'atomic_fetch_dec',
       'atomic64_fetch_add', 'atomic_long_fetch_add', 'atomic_fetch_andnot', 'atomic_fetch_add_unless')
_notes('atomics', 'true if the exchange happened; if not, the value found is written into the variable that held the expected one', 'try_cmpxchg', 'try_cmpxchg64',
       'atomic_try_cmpxchg', 'atomic64_try_cmpxchg', 'atomic_long_try_cmpxchg', 'try_cmpxchg_acquire', 'try_cmpxchg_release', 'atomic_try_cmpxchg_acquire',
       'atomic_try_cmpxchg_release', 'atomic_long_try_cmpxchg_acquire', 'atomic_long_try_cmpxchg_release', 'raw_try_cmpxchg', 'arch_try_cmpxchg')
_notes('atomics', 'returns the NEW value', 'atomic_add_return', 'atomic_sub_return', 'atomic_inc_return', 'atomic_dec_return', 'atomic64_add_return', 'atomic64_sub_return',
       'atomic64_inc_return', 'atomic64_dec_return', 'atomic_long_add_return', 'atomic_long_inc_return', 'atomic_long_dec_return', 'atomic_long_sub_return')
_notes('atomics', 'a plain load or store that other processors may race with; one access (in Rust: an atomic type or read_volatile / write_volatile)', 'atomic_read',
       'atomic_set', 'atomic64_read', 'atomic64_set', 'atomic_long_read', 'atomic_long_set', 'atomic_read_acquire', 'atomic_set_release', 'atomic_inc', 'atomic_dec',
       'atomic_add', 'atomic_sub', 'atomic64_inc', 'atomic64_dec', 'atomic64_add', 'atomic64_sub', 'atomic_long_inc', 'atomic_long_dec', 'atomic_long_add', 'atomic_long_sub',
       'atomic_or', 'atomic_and', 'atomic_andnot', 'atomic_xor', 'atomic_long_or', 'atomic_long_and', 'atomic_long_andnot')
_notes('reference counts', 'does not wrap: at the limit it stays at REFCOUNT_SATURATED and warns. refcount_dec_and_test is true when it reaches 0', 'refcount_inc',
       'refcount_dec', 'refcount_add', 'refcount_sub_and_test', 'refcount_dec_and_test', 'refcount_inc_not_zero', 'refcount_add_not_zero', 'refcount_set', 'refcount_read',
       'refcount_dec_not_one', 'refcount_dec_if_one', 'refcount_dec_and_lock', 'refcount_dec_and_mutex_lock')
_notes('reference counts', 'returns 1 if this call released the object', 'kref_put', 'kref_put_mutex', 'kref_put_lock')
_notes('time', 'compares counters that wrap around: it is computed as a signed difference and stays right across the wrap; a plain < or > does not', 'time_after',
       'time_before', 'time_after_eq', 'time_before_eq', 'time_in_range', 'time_in_range_open', 'time_after64', 'time_before64', 'time_after_eq64', 'time_before_eq64',
       'time_is_before_jiffies', 'time_is_after_jiffies', 'time_is_before_eq_jiffies', 'time_is_after_eq_jiffies', 'ktime_after', 'ktime_before')
_notes('types', 'first CASTS both sides to the type given, which can cut bits off or change the sign', 'min_t', 'max_t', 'clamp_t')
_notes('types', 'both sides are compared in their common C type after the usual promotions; the macro refuses mixed signedness at build time', 'min', 'max', 'clamp', 'min3', 'max3')
_notes('overflow', 'does not wrap: on overflow the result is SIZE_MAX', 'struct_size', 'struct_size_t', 'array_size', 'array3_size', 'flex_array_size', 'size_add', 'size_mul', 'size_sub')
_notes('overflow', 'returns true if it overflowed; the wrapped result is stored all the same', 'check_add_overflow', 'check_sub_overflow', 'check_mul_overflow',
       'check_shl_overflow', '__builtin_add_overflow', '__builtin_sub_overflow', '__builtin_mul_overflow')
_notes('warnings', 'has the value of its condition, and the code after it still runs', 'WARN_ON', 'WARN_ON_ONCE', 'WARN', 'WARN_ONCE', 'WARN_RATELIMIT', 'WARN_ON_FUNCTION_MISMATCH')
_notes('warnings', 'stops the kernel: nothing after it runs', 'BUG', 'BUG_ON', 'panic')
_notes('patched code', 'a branch that is patched into the code while the kernel runs; in the lab it is an ordinary variable', 'static_branch_likely', 'static_branch_unlikely',
       'static_key_false', 'static_key_true', 'static_branch_enable', 'static_branch_disable', 'static_key_enabled', 'static_branch_inc', 'static_branch_dec')
_notes('patched code', 'a call whose target is patched while the kernel runs', 'static_call', 'static_call_cond', 'static_call_update', 'static_call_query')
_notes('patched code', 'instructions that are replaced at boot depending on the processor', 'alternative', 'alternative_2', 'alternative_input', 'alternative_io',
       'alternative_call', 'alternative_call_2', 'ALTERNATIVE', 'ALTERNATIVE_2', 'asm_inline')
_notes('RCU', 'one read of a pointer that a writer may replace at any time; what it points to stays valid only until the read side ends', 'rcu_dereference',
       'rcu_dereference_check', 'rcu_dereference_protected', 'rcu_dereference_raw', 'rcu_dereference_bh', 'rcu_dereference_sched', 'rcu_dereference_rtnl',
       'srcu_dereference', 'rcu_dereference_raw_check')
_notes('RCU', 'the value of the pointer only: not to be followed', 'rcu_access_pointer')
_notes('RCU', 'publishes the pointer; the object must be complete before, because readers may follow it at once', 'rcu_assign_pointer', 'RCU_INIT_POINTER', 'rcu_replace_pointer')
_notes('ordering between processors', 'orders memory accesses as other processors see them: a test on one thread cannot see whether it is there',
       'smp_mb', 'smp_rmb', 'smp_wmb', 'smp_store_release', 'smp_load_acquire', 'smp_mb__before_atomic', 'smp_mb__after_atomic', 'smp_mb__after_spinlock', 'smp_store_mb',
       'smp_cond_load_relaxed', 'smp_cond_load_acquire', 'barrier', 'mb', 'rmb', 'wmb', 'barrier_data', 'smp_acquire__after_ctrl_dep')
_notes('per-processor data', 'a variable that exists once per processor. `this_cpu_*` is one instruction that cannot be interrupted half way; `__this_cpu_*` and '
       '`raw_cpu_*` need preemption off', 'this_cpu_read', 'this_cpu_write', 'this_cpu_add', 'this_cpu_sub', 'this_cpu_inc', 'this_cpu_dec', 'this_cpu_xchg',
       'this_cpu_cmpxchg', 'this_cpu_ptr', '__this_cpu_read', '__this_cpu_write', '__this_cpu_add', '__this_cpu_sub', '__this_cpu_inc', '__this_cpu_dec', 'raw_cpu_read',
       'raw_cpu_write', 'raw_cpu_ptr', 'per_cpu', 'per_cpu_ptr', 'get_cpu_var', 'put_cpu_var', 'this_cpu_try_cmpxchg', 'raw_cpu_add', 'raw_cpu_inc')
_notes('cleanup', 'the cleanup runs by itself when the variable leaves its scope, in the reverse order of the declarations; no_free_ptr() and return_ptr() cancel it',
       'guard', 'scoped_guard', 'scoped_cond_guard', '__free', 'CLASS', 'no_free_ptr', 'return_ptr', 'retain_and_null_ptr', '__cleanup')
_notes('locks', 'a macro that WRITES its `flags` argument (the interrupt state to restore later)', 'spin_lock_irqsave', 'raw_spin_lock_irqsave', 'local_irq_save',
       'read_lock_irqsave', 'write_lock_irqsave', 'spin_trylock_irqsave', 'raw_local_irq_save', 'local_lock_irqsave', 'write_seqlock_irqsave')
_notes('locks', 'returns 1 (true) if it got the lock, 0 if not', 'mutex_trylock', 'spin_trylock', 'raw_spin_trylock', 'read_trylock', 'write_trylock', 'down_read_trylock',
       'down_write_trylock', 'spin_trylock_bh', 'spin_trylock_irq', 'rtnl_trylock', 'folio_trylock', 'trylock_page', 'mmap_read_trylock', 'mmap_write_trylock')
_notes('locks', 'returns 0 if it GOT the semaphore and 1 if not: the opposite of mutex_trylock and spin_trylock', 'down_trylock')
_notes('locks', 'returns 0, or -EINTR when a signal came first (then the lock is NOT held)', 'mutex_lock_interruptible', 'mutex_lock_killable', 'down_interruptible',
       'down_killable', 'down_read_killable', 'down_write_killable', 'down_read_interruptible', 'mmap_read_lock_killable', 'mmap_write_lock_killable')
_notes('preemption', 'TWO steps on a preemptible build (CONFIG_PREEMPTION): it lowers the preempt count and, when the count is then zero, calls the scheduler '
       '(`__preempt_schedule()`, in the compiled code a call of `preempt_schedule_thunk`). A bare decrement is not the same', 'preempt_enable', 'preempt_enable_notrace', 'put_cpu', 'put_cpu_var',
       'put_cpu_ptr', 'migrate_enable')
_notes('preemption', 'lowers the preempt count WITHOUT looking whether the scheduler should run', 'preempt_enable_no_resched', 'preempt_enable_no_resched_notrace', 'sched_preempt_enable_no_resched')
_notes('preemption', 'raises the preempt count (where the kernel is built with one, CONFIG_PREEMPT_COUNT)', 'preempt_disable', 'preempt_disable_notrace', 'get_cpu', 'migrate_disable')
_notes('preemption', 'ends in preempt_enable(): after giving the lock back it lowers the preempt count and, on a preemptible build, calls the scheduler when the count is then '
       'zero. On a kernel for one processor that is all an unlock does', 'spin_unlock', 'spin_unlock_irq', 'spin_unlock_irqrestore', 'spin_unlock_bh', 'raw_spin_unlock',
       'raw_spin_unlock_irq', 'raw_spin_unlock_irqrestore', 'raw_spin_unlock_bh', 'read_unlock', 'read_unlock_irq', 'read_unlock_irqrestore', 'read_unlock_bh', 'write_unlock',
       'write_unlock_irq', 'write_unlock_irqrestore', 'write_unlock_bh', 'task_unlock', 'bit_spin_unlock', 'write_sequnlock', 'write_sequnlock_irqrestore', 'write_sequnlock_irq')
_notes('preemption', 'where RCU is not preemptible (no CONFIG_PREEMPT_RCU) this is preempt_disable(): it raises the preempt count', 'rcu_read_lock', 'rcu_read_lock_sched', 'rcu_read_lock_sched_notrace')
_notes('preemption', 'where RCU is not preemptible (no CONFIG_PREEMPT_RCU) this is preempt_enable(): it lowers the preempt count and, on a preemptible build, calls the '
       'scheduler when the count is then zero', 'rcu_read_unlock', 'rcu_read_unlock_sched', 'rcu_read_unlock_sched_notrace')
_notes('waiting', 'returns 0 when the time ran out with the condition still false, otherwise the time that was left (at least 1)', 'wait_event_timeout',
       'wait_for_completion_timeout', 'wait_for_completion_io_timeout', 'wait_event_idle_timeout')
_notes('waiting', 'returns 0 when the time ran out, the time left (at least 1) when the event came, or -ERESTARTSYS when a signal came', 'wait_event_interruptible_timeout',
       'wait_event_killable_timeout', 'wait_for_completion_interruptible_timeout', 'wait_for_completion_killable_timeout')
_notes('waiting', 'returns 0, or -ERESTARTSYS when a signal came first', 'wait_event_interruptible', 'wait_event_killable', 'wait_for_completion_interruptible',
       'wait_for_completion_killable', 'wait_event_interruptible_lock_irq', 'wait_event_freezable')
_notes('timers and work', 'returns whether it had been pending (1) or not (0)', 'mod_timer', 'del_timer', 'del_timer_sync', 'timer_delete', 'timer_delete_sync',
       'cancel_work_sync', 'cancel_delayed_work', 'cancel_delayed_work_sync', 'hrtimer_cancel', 'hrtimer_try_to_cancel', 'mod_delayed_work', 'timer_reduce', 'cancel_work')
_notes('timers and work', 'returns false if it was already queued (then nothing was done)', 'queue_work', 'schedule_work', 'queue_delayed_work', 'schedule_delayed_work',
       'queue_work_on', 'schedule_work_on', 'schedule_delayed_work_on')
_notes('memory', 'returns NULL on failure. For a size of 0 it returns ZERO_SIZE_PTR (the address 16): not NULL, and not to be followed', 'kmalloc', 'kzalloc', 'kcalloc',
       'kmalloc_array', 'krealloc', 'krealloc_array', 'kmalloc_node', 'kzalloc_node', 'kvmalloc', 'kvzalloc', 'kvcalloc', 'kvmalloc_array', 'kmemdup', 'kmemdup_array', 'kmalloc_obj',
       'kzalloc_obj', 'kmalloc_objs', 'kzalloc_objs', 'kzalloc_flex', 'kmalloc_flex')
_notes('memory', 'returns NULL on failure', 'vmalloc', 'vzalloc', 'kstrdup', 'kstrndup', 'kasprintf', 'kvasprintf', 'kstrdup_const', 'kmem_cache_alloc', 'kmem_cache_zalloc',
       'alloc_pages', 'alloc_page', '__get_free_pages', '__get_free_page', 'get_zeroed_page', 'ioremap', 'ioremap_wc', 'alloc_workqueue', 'dma_alloc_coherent', 'mempool_alloc',
       'devm_kzalloc', 'devm_kmalloc', 'devm_kcalloc', 'devm_kstrdup', 'kmem_cache_create', 'alloc_percpu', '__alloc_percpu', 'folio_alloc', 'find_vma', 'fget', 'fget_raw',
       'get_pid_task', 'find_task_by_vpid', 'd_make_root', 'iget_locked', 'new_inode', 'alloc_inode', 'd_alloc', 'd_alloc_name', 'kobject_create_and_add', 'bio_alloc')
_notes('memory', 'returns an error pointer on failure, never NULL', 'kthread_run', 'kthread_create', 'kthread_create_on_node', 'kthread_create_on_cpu', 'filp_open', 'getname',
       'getname_kernel', 'debugfs_create_dir', 'debugfs_create_file', 'class_create', 'device_create', 'devm_ioremap_resource', 'devm_platform_ioremap_resource',
       'anon_inode_getfile', 'lookup_one_len', 'dentry_open', 'file_open_name', 'alloc_file_pseudo', 'copy_process', 'fork_idle', 'd_splice_alias', 'mount_nodev',
       'vfs_kern_mount', 'kern_mount', 'crypto_alloc_shash', 'crypto_alloc_skcipher')
_notes('memory', 'returns an address, or a negative error number in the same `unsigned long` (test it with IS_ERR_VALUE)', 'vm_mmap', 'do_mmap', 'vm_mmap_pgoff',
       'get_unmapped_area', 'vm_brk_flags', 'do_brk_flags', 'mmap_region')
_notes('ids', 'returns the new number, or a negative error number', 'idr_alloc', 'idr_alloc_cyclic', 'ida_alloc', 'ida_alloc_range', 'ida_alloc_min', 'ida_alloc_max',
       'ida_simple_get', 'get_unused_fd_flags', 'anon_inode_getfd', 'xa_alloc', 'bitmap_find_free_region')
_notes('privileges', 'besides its answer it sets PF_SUPERPRIV in the flags of the running task when the answer is yes', 'capable', 'ns_capable', 'file_ns_capable',
       'ns_capable_setid', 'capable_wrt_inode_uidgid')
_notes('byte order', 'changes nothing on this processor (x86 is little endian)', 'le16_to_cpu', 'le32_to_cpu', 'le64_to_cpu', 'cpu_to_le16', 'cpu_to_le32', 'cpu_to_le64',
       'le16_to_cpup', 'le32_to_cpup', 'le64_to_cpup', 'get_unaligned_le16', 'get_unaligned_le32', 'get_unaligned_le64', 'put_unaligned_le16', 'put_unaligned_le32', 'put_unaligned_le64')
_notes('byte order', 'swaps the bytes on this processor (x86 is little endian)', 'be16_to_cpu', 'be32_to_cpu', 'be64_to_cpu', 'cpu_to_be16', 'cpu_to_be32', 'cpu_to_be64',
       'be16_to_cpup', 'be32_to_cpup', 'be64_to_cpup', 'ntohs', 'ntohl', 'htons', 'htonl', 'get_unaligned_be16', 'get_unaligned_be32', 'get_unaligned_be64',
       'put_unaligned_be16', 'put_unaligned_be32', 'put_unaligned_be64', 'swab16', 'swab32', 'swab64')

# Constructs a test on one thread cannot tell from their absence (step 6.4a of anvil/PHASE6.md: "verified, single-threaded").
CONCURRENT_GROUPS = ('one access', 'atomics', 'RCU', 'ordering between processors', 'per-processor data', 'reference counts')
# What no process can give a function honestly: it names why a function is set aside when no input contract runs cleanly.
BLOCKERS = {'where memory lies (addresses, page tables)': 'computes with real addresses or walks page tables: a test process has no kernel address space',
            'hardware': 'talks to hardware: the answers come from the test input, never from a device'}


def _alt(names):
    return '|'.join(sorted(map(re.escape, names), key=len, reverse=True))


_CALLED = re.compile(r'(?<![\w.>])(' + _alt({*LOCKS, *SLEEPS, *ASSERTS, *NONDET, *NOTES}) + r')\s*\(')
_BARE = re.compile(r'(?<![\w.>])(' + _alt(BARE) + r')\b(?!\s*\()')
_GFP = re.compile(r'\b(' + _alt({*SLEEPS_GFP, *NO_SLEEP_GFP}) + r')\b')
_CONFIG = re.compile(r'\bCONFIG_\w+')
_ENABLED = re.compile(r'\b(IS_ENABLED|IS_BUILTIN|IS_MODULE|IS_REACHABLE)\s*\(\s*(CONFIG_\w+)\s*\)')
_ERRNO = re.compile(r'-\s*(E[A-Z0-9]{2,})\b')
_CLEANUP = re.compile(rb'\b_{0,2}cleanup_{0,2}\s*\(\s*([A-Za-z_]\w*)\s*\)')      # as context.CLEANUP: __attribute__((__cleanup__(fn)))


# ---- text as written ------------------------------------------------------------------------------------------------
def bare(text):
    """The source with comments and the insides of string and character literals blanked: same length, same lines."""
    out, i, n = list(text), 0, len(text)
    while i < n:
        ch = text[i]
        if ch == '/' and i + 1 < n and text[i + 1] == '*':
            j = text.find('*/', i + 2)
            j = n if j < 0 else j + 2
            for k in range(i, j):
                if out[k] != '\n':
                    out[k] = ' '
            i = j
        elif ch == '/' and i + 1 < n and text[i + 1] == '/':
            j = text.find('\n', i)
            j = n if j < 0 else j
            out[i:j] = ' ' * (j - i)
            i = j
        elif ch in '"\'':
            j = i + 1
            while j < n and text[j] != ch and text[j] != '\n':
                j += 2 if text[j] == '\\' else 1
            for k in range(i + 1, min(j, n)):
                if out[k] != '\n':
                    out[k] = ' '
            i = j + 1
        else:
            i += 1
    return ''.join(out)


def span(lines, rec):
    """(first line of the comment above, first line of the declaration, last line) of a function in its file, counted
    from 0, or None. As context.original finds them."""
    a, b = rec['line'] - 1, rec['end']
    if not (0 <= a < b <= len(lines)):
        return None
    # The return type may stand on a line of its own above. A whole macro call above (`DEFINE_FREE(kfree, ...)` over
    # `DEFINE_FREE(kfree_sensitive, ...)`) is another function's text, not the start of this one.
    while (a > 0 and lines[a - 1].strip() and not lines[a - 1].strip().endswith((';', '}', '*/')) and not lines[a - 1].startswith('#')
           and not re.match(r'[A-Za-z_]\w*\s*\(.*\)\s*$', lines[a - 1])):
        a -= 1
    top = a
    if top > 0 and lines[top - 1].strip().endswith('*/'):
        k = top - 1
        while k > 0 and '/*' not in lines[k]:
            k -= 1
        if top - k < 80:
            top = k
    return top, a, b - 1


def kerneldoc(lines, top, a, name, params):
    """The comment above a function, read as kernel-doc where it is one.
    Returns None without a comment, else dict(kind='kernel-doc' | 'comment', first, last (lines from 1), summary,
    params {name: text}, sections {title: (text, line)}, stale [why], mentions [(line, text)])."""
    if top >= a:
        return None
    block = lines[top:a]
    while block and not block[-1].strip():
        block.pop()
    if not block:
        return None
    body = []
    for k, l in enumerate(block):
        s = l.strip()
        s = re.sub(r'^/\*+\s?', '', s) if k == 0 else re.sub(r'^\*+/?\s?', '', s) if s.startswith('*') else s
        s = re.sub(r'\s*\*+/\s*$', '', s)
        body.append((top + k + 1, s.rstrip()))
    d = dict(kind='kernel-doc' if block[0].lstrip().startswith('/**') else 'comment', first=top + 1, last=top + len(block), summary='', params={}, sections={}, stale=[], mentions=[])
    hint = re.compile(r'\b(must (?:be )?(?:called|hold|held|not)|caller(?:s)? (?:must|should|hold|holds|is|are)|called (?:with|under|from|in)|(?:is|are|be) held|context|'
                      r'may sleep|might sleep|can sleep|cannot sleep|can\'t sleep|must not sleep|atomic|interrupt|irq|lock(?:ed|s)?\b|rcu|preempt|returns?\b|return value)', re.I)
    for no, s in body:
        if s and hint.search(s):
            d['mentions'].append((no, s[:200]))
    if d['kind'] != 'kernel-doc':
        d['summary'] = next((s for _, s in body if s), '')[:200]
        return d
    rows = [(no, s) for no, s in body if s or True]
    head = next(((no, s) for no, s in rows if s), None)
    if head:
        m = re.match(r'(?:function\s+)?([\w.]+)\s*(?:\(\))?\s*(?:[-:]+\s*(.*))?$', head[1])
        if m:
            d['named'], d['summary'] = m.group(1), (m.group(2) or '')[:200]
            if m.group(1) != name and not m.group(1).startswith(('struct', 'typedef', 'DOC')):
                d['stale'].append(f"the comment is about `{m.group(1)}`, the function is `{name}` (line {head[0]})")
    cur = None
    for no, s in rows[1:] if head else rows:
        m = re.match(r'@([\w.]+|\.\.\.)\s*:\s*(.*)$', s)
        if m:
            cur = ('p', m.group(1)); d['params'][m.group(1)] = [m.group(2), no]
            continue
        m = re.match(r'(Context|Return|Returns|Return value|Returns value|Locking|Note|Notes|NOTE|Warning|WARNING|Description)\s*:\s*(.*)$', s)
        if m:
            title = {'Returns': 'Return', 'Return value': 'Return', 'Returns value': 'Return', 'Notes': 'Note', 'NOTE': 'Note', 'WARNING': 'Warning'}.get(m.group(1), m.group(1))
            cur = ('s', title)
            d['sections'].setdefault(title, [m.group(2), no])
            continue
        if not s:
            cur = None if cur and cur[0] == 'p' else cur
            if cur and cur[0] == 's':
                cur = None
            continue
        if cur and cur[0] == 'p':
            d['params'][cur[1]][0] += ' ' + s
        elif cur and cur[0] == 's':
            d['sections'][cur[1]][0] += ' ' + s
        elif re.match(r'(Returns?|Return value)\b', s) and 'Return' not in d['sections']:      # "Returns 0 on success." without a colon
            d['sections']['Return'] = [s, no]; cur = ('s', 'Return')
    documented = {p.split('.')[0] for p in d['params'] if p != '...'}
    real = {p for p in params if p}
    if real or documented:
        gone = sorted(documented - real)
        if gone and real:
            d['stale'].append('the comment describes parameters the function does not have: ' + ', '.join(gone))
        missing = sorted(real - documented)
        if missing and documented:
            d['undocumented'] = missing
    d['params'] = {k: (v[0][:300], v[1]) for k, v in d['params'].items()}
    d['sections'] = {k: (v[0][:600], v[1]) for k, v in d['sections'].items()}
    return d


def conditions(lines):
    """For every line of a file the preprocessor conditions it stands under: [[(line from 1, directive text), ...], ...].
    An #else or #elif keeps the line of its #if and says so."""
    out, stack = [], []
    for i, l in enumerate(lines):
        s = l.lstrip()
        if s.startswith('#'):
            m = re.match(r'#\s*(if|ifdef|ifndef|elif|else|endif)\b(.*)', s)
            if m:
                k, rest = m.group(1), re.sub(r'/\*.*?\*/|//.*', '', m.group(2)).strip()
                if k in ('if', 'ifdef', 'ifndef'):
                    stack = stack + [(i + 1, f'#{k} {rest}'.strip())]
                elif k in ('elif', 'else') and stack:
                    first = stack[-1][1].split(' / ')[0]
                    stack = stack[:-1] + [(stack[-1][0], f'{first} / #{k} {rest}'.strip() + f' (line {i + 1})')]
                elif k == 'endif' and stack:
                    stack = stack[:-1]
        out.append(stack)
    return out


def _three(expr, config):
    """A preprocessor condition under this configuration: True, False, or None when it cannot be said from CONFIG_ options alone."""
    def atom(m):
        n = m.group(1) or m.group(2)
        if not n.startswith('CONFIG_'):
            return ' U '
        return ' T ' if config.get(n, 'not set') != 'not set' else ' F '
    t = re.sub(r'\bdefined\s*\(\s*(\w+)\s*\)|\bdefined\s+(\w+)', atom, expr)
    t = re.sub(r'\b(?:IS_ENABLED|IS_BUILTIN|IS_REACHABLE)\s*\(\s*(\w+)\s*\)()', atom, t)
    toks = re.findall(r'\|\||&&|!|\(|\)|[TFU]\b|\S', t)
    if any(k not in ('||', '&&', '!', '(', ')', 'T', 'F', 'U') for k in toks):
        return None
    pos = [0]

    def unary():
        if pos[0] >= len(toks):
            raise ValueError
        k = toks[pos[0]]; pos[0] += 1
        if k == '!':
            v = unary()
            return None if v is None else not v
        if k == '(':
            v = either()
            if pos[0] >= len(toks) or toks[pos[0]] != ')':
                raise ValueError
            pos[0] += 1
            return v
        if k in 'TFU':
            return {'T': True, 'F': False, 'U': None}[k]
        raise ValueError

    def both():
        v = unary()
        while pos[0] < len(toks) and toks[pos[0]] == '&&':
            pos[0] += 1
            w = unary()
            v = False if v is False or w is False else None if v is None or w is None else True
        return v

    def either():
        v = both()
        while pos[0] < len(toks) and toks[pos[0]] == '||':
            pos[0] += 1
            w = both()
            v = True if v is True or w is True else None if v is None or w is None else False
        return v

    try:
        v = either()
        return v if pos[0] == len(toks) else None
    except ValueError:
        return None


def live(stack, config):
    """Is a line under these conditions (one row of `conditions`) compiled in this build? True, False or None (not decidable here)."""
    out = True
    for _, text in stack:
        parts = text.split(' / ')
        m = re.match(r'#(ifdef|ifndef|if)\s*(.*)$', parts[0])
        if not m:
            return None
        head = _three(m.group(2), config) if m.group(1) == 'if' else _three(f'defined({m.group(2).split()[0]})', config) if m.group(2).split() else None
        if m.group(1) == 'ifndef' and head is not None:
            head = not head
        v = head
        if len(parts) > 1:
            last = re.sub(r'\s*\(line \d+\)$', '', parts[-1])
            if last.startswith('#else') and len(parts) == 2:
                v = None if head is None else not head
            elif last.startswith('#elif') and len(parts) == 2:
                e = _three(last[5:], config)
                v = False if head is True else None if head is None or e is None else e
            else:
                v = None      # a chain of #elif: not followed
        if v is False:
            return False
        out = None if v is None or out is None else True
    return out


def config_values(text):
    """{CONFIG_X: value} of a kernel .config: 'y', 'm', a number or text; options that are off are 'not set'."""
    out = {}
    for l in text.splitlines():
        m = re.match(r'(CONFIG_\w+)=(.*)$', l)
        if m:
            out[m.group(1)] = m.group(2).strip('"')
            continue
        m = re.match(r'# (CONFIG_\w+) is not set', l)
        if m:
            out[m.group(1)] = 'not set'
    return out


def _proof(file, no, lines):
    """One proof: where, and what stands there."""
    text = lines[no - 1].strip() if 0 < no <= len(lines) else ''
    return [file, no, re.sub(r'\s+', ' ', text)[:150]]


def text_facts(rec, lines, config=None, defined=None):
    """Everything the text as written says about one function. `lines`: its whole file. `config`: config_values of the
    build. `defined`: {interface name: (file, line)} where this build defines the interfaces of NOTES.
    Returns a dict of raw findings; `card` makes the answers of them."""
    sp = span(lines, rec)
    if sp is None:
        return None
    top, a, last = sp
    f = rec['file']
    code = bare('\n'.join(lines[a:last + 1])).split('\n')
    params = [p['name'] for p in rec.get('params', [])]
    out = dict(first=a + 1, last=last + 1, locks=[], sleeps=[], asserts=[], nondet=[], notes=[], gfp=[], config=[], writes=[], gotos=[], errnos=[], dead=0)
    cond = conditions(lines)
    for k, l in enumerate(code):
        no = a + k + 1
        # Text under a conditional that is off in this build is not this function: `check_acl` is fifteen lines with
        # IS_ERR() as written and `return -EAGAIN;` as compiled. The conditional itself is kept, as a fact (config).
        if config is not None and not re.match(r'\s*#', lines[no - 1]) and live(cond[no - 1][len(cond[a]):], config) is False:
            out['dead'] += 1
            continue
        for m in _CALLED.finditer(l):
            n = m.group(1)
            if n == rec['name'] and k == 0:
                continue
            arg = _argument(code, k, m.end())
            pr = _proof(f, no, lines)
            if n in LOCKS:
                kind, what, sleeps, atomic = LOCKS[n]
                out['locks'].append(dict(name=n, kind=kind, what=what, on=arg, atomic=atomic, proof=pr))
                if sleeps and what == 'take':
                    out['sleeps'].append(dict(name=n, why=f'takes a {kind}, which waits asleep when it is held', proof=pr))
            if n in SLEEPS:
                out['sleeps'].append(dict(name=n, why=SLEEPS[n], cond=n == 'might_sleep_if', proof=pr))
            if n in ASSERTS:
                out['asserts'].append(dict(name=n, why=ASSERTS[n], on=arg, proof=pr))
            if n in NONDET:
                out['nondet'].append(dict(name=n, kind=NONDET[n], proof=pr))
            if n in NOTES:
                out['notes'].append(dict(name=n, group=NOTES[n][0], note=NOTES[n][1], proof=pr, **({'defined': list(defined[n])} if defined and n in defined else {})))
        for m in _BARE.finditer(l):
            n = m.group(1)
            if n in params:
                continue
            out['nondet'].append(dict(name=n, kind=NONDET[n], proof=_proof(f, no, lines)))
        for m in _GFP.finditer(l):
            out['gfp'].append(dict(name=m.group(1), sleeps=m.group(1) in SLEEPS_GFP, proof=_proof(f, no, lines)))
        for m in _ENABLED.finditer(l):
            out['config'].append(dict(option=m.group(2), how=m.group(1) + '() in the code', proof=_proof(f, no, lines)))
        if re.match(r'\s*#\s*(if|ifdef|ifndef|elif)\b', lines[no - 1]):
            for o in dict.fromkeys(_CONFIG.findall(lines[no - 1])):
                out['config'].append(dict(option=o, how='a conditional inside the function', proof=_proof(f, no, lines)))
            continue
        if re.search(r'\bgoto\s+\w+\s*;', l):
            out['gotos'].append(no)
        for p in params:
            if p and re.search(r'(?<![\w.>])(?:\*\s*' + re.escape(p) + r'\s*(?:=(?!=)|[-+|&^]=|<<=|>>=|\+\+|--)|' + re.escape(p) + r'\s*(?:->|\[)[^;=!<>]*?(?:[^=!<>]=(?!=)|[-+|&^]=|<<=|>>=|\+\+|--))', l):
                out['writes'].append(dict(param=p, proof=_proof(f, no, lines)))
    out['errnos'] = sorted({m.group(1) for l in code for m in _ERRNO.finditer(l) if re.search(r'\breturn\b|=\s*-\s*E|ERR_PTR', l)})
    # conditions around the whole function, from the file
    for no, text in cond[a] if a < len(lines) else []:
        for o in dict.fromkeys(_CONFIG.findall(text)):
            out['config'].append(dict(option=o, how='the function stands inside ' + text, proof=_proof(f, no, lines)))
    seen = set()
    cfg = []
    for c in out['config']:
        k = (c['option'], c['proof'][1])
        if k not in seen:
            seen.add(k)
            if config is not None:
                c['here'] = config.get(c['option'], 'not set')
            cfg.append(c)
    out['config'] = cfg
    out['doc'] = kerneldoc(lines, top, a, rec['name'], params)
    return out


def _argument(code, k, at, most=80):
    """The first argument of a call that opens just before position `at` of line k: text, without nested calls' insides."""
    l = code[k][at:]
    depth, buf = 0, []
    for ch in l:
        if ch in '([':
            depth += 1
        elif ch in ')]':
            if depth == 0:
                break
            depth -= 1
        elif ch == ',' and depth == 0:
            break
        buf.append(ch)
    return re.sub(r'\s+', ' ', ''.join(buf)).strip()[:most]


def defined_in(pack, config=None, names=None):
    """{interface: (file, line)} for the interfaces of NOTES: the #define or the kernel-doc comment that introduces each
    in this build's source pack. A translator can read there what the note claims. Many are defined several times, one
    per configuration (preempt_enable() three times): with `config`, the definition this build compiles is the one named."""
    names = set(names or NOTES)
    best, want = {}, re.compile(r'^\s*#\s*define\s+(' + _alt(names) + r')\b|^\s*\*\s*(' + _alt(names) + r')\s*(?:\(\))?\s*-\s')
    for file in sorted(pack, key=lambda f: (not f.startswith('include/'), f)):
        text = pack[file]
        if file.startswith(('scripts/', 'tools/', 'usr/')) or '#define' not in text and '/**' not in text:      # programs of the build machine have their own copies
            continue
        lines = cond = None
        for i, l in enumerate(text.split('\n')):
            if '#' not in l and '*' not in l:
                continue
            m = want.match(l)
            if not m:
                continue
            n = m.group(1) or m.group(2)
            score = 1
            if config is not None and m.group(1):
                if cond is None:
                    lines = text.split('\n'); cond = conditions(lines)
                v = live(cond[i], config)
                score = 0 if v is False else 2 if v else 1
            if n not in best or score > best[n][0]:
                best[n] = (score, file, i + 1)
    return {n: (f, no) for n, (score, f, no) in best.items() if score}


# ---- the compiler's reading: what each `return` can give back -----------------------------------------------------
UNKNOWN_CAP = 24       # more distinct numbers than this and the set says nothing useful


def _empty():
    return dict(ints=set(), null=False, errptr=False, errno=False, bool=False, addr=False, calls=set(), unknown=[])


def _merge(a, b):
    a['ints'] |= b['ints']; a['calls'] |= b['calls']
    for k in ('null', 'errptr', 'errno', 'bool', 'addr'):
        a[k] = a[k] or b[k]
    a['unknown'] += [u for u in b['unknown'] if u not in a['unknown']]
    return a


def _wrap(v, bits, signed):
    v &= (1 << bits) - 1
    return v - (1 << bits) if signed and v >> (bits - 1) else v


def _literal(tok):
    s = tok.rstrip('uUlL')
    try:
        if s[:2] in ('0x', '0X'):
            return int(s, 16)
        if s[:2] in ('0b', '0B'):
            return int(s[2:], 2)
        if len(s) > 1 and s[0] == '0':
            return int(s, 8)
        return int(s)
    except ValueError:
        return None


class Returns:
    """What one function can return, read from the syntax tree of its unit. Flow-insensitive: a local variable can hold
    whatever is ever assigned to it, as long as every assignment is visible (its address is never taken, no inline
    assembly names it). Anything else is unknown, and says why."""

    def __init__(self, fn, src, census_mod, ci):
        self.fn, self.src, self.census, self.ci = fn, src, census_mod, ci
        self.K, self.T = ci.CursorKind, ci.TypeKind
        self.assign, self.init, self.dirty = {}, {}, set()
        self.asm = b''
        self._scan(fn)

    def _text(self, c):
        return self.src[c.extent.start.offset:c.extent.end.offset]

    def _op(self, c, kids):
        """The operator of a binary expression: the first token after its left operand."""
        end0 = kids[0].extent.end.offset
        for t in c.get_tokens():
            if t.extent.start.offset >= end0:
                return t.spelling
        return ''

    def _first(self, c):
        return next((t.spelling for t in c.get_tokens()), '')

    def _var(self, c):
        """The local variable or parameter an expression is, or None."""
        K = self.K
        for _ in range(6):
            if c.kind == K.DECL_REF_EXPR:
                r = c.referenced
                if r is not None and r.kind in (K.VAR_DECL, K.PARM_DECL) and r.semantic_parent is not None and r.semantic_parent.kind == K.FUNCTION_DECL:
                    return r.get_usr() or r.spelling
                return None
            if c.kind not in (K.PAREN_EXPR, K.UNEXPOSED_EXPR):
                return None
            kids = [x for x in c.get_children() if x.kind.is_expression()]
            if len(kids) != 1:
                return None
            c = kids[0]
        return None

    def _scan(self, fn):
        K = self.K
        for c in fn.walk_preorder():
            k = c.kind
            if k in (K.ASM_STMT, K.MS_ASM_STMT):
                self.asm += self._text(c) + b' '
            elif k == K.VAR_DECL and c.semantic_parent is not None and c.semantic_parent.kind == K.FUNCTION_DECL:
                kids = [x for x in c.get_children() if x.kind.is_expression()]
                if kids:
                    self.init[c.get_usr() or c.spelling] = kids[-1]
            elif k == K.BINARY_OPERATOR:
                kids = list(c.get_children())
                if len(kids) == 2 and self._op(c, kids) == '=':
                    v = self._var(kids[0])
                    if v:
                        self.assign.setdefault(v, []).append(kids[1])
            elif k == K.COMPOUND_ASSIGNMENT_OPERATOR:
                kids = list(c.get_children())
                v = self._var(kids[0]) if kids else None
                if v:
                    self.dirty.add(v)
            elif k == K.UNARY_OPERATOR:
                toks = [t.spelling for t in c.get_tokens()]
                kids = list(c.get_children())
                if toks and kids and (toks[0] in ('&', '++', '--') or toks[-1] in ('++', '--')):
                    v = self._var(kids[0])
                    if v:
                        self.dirty.add(v)

    def scalar(self, t):
        return self.census.scalar(t)

    def value(self, c, depth=0, seen=()):
        """The set of values of one expression."""
        K, T = self.K, self.T
        s = _empty()
        if depth > 12:
            s['unknown'].append('an expression too deep to follow')
            return s
        k = c.kind
        if k in (K.PAREN_EXPR, K.UNEXPOSED_EXPR, K.CSTYLE_CAST_EXPR):
            kids = [x for x in c.get_children() if x.kind.is_expression()]
            if len(kids) != 1:
                s['unknown'].append('an expression the parser does not open')
                return s
            inner = self.value(kids[0], depth + 1, seen)
            t = c.type.get_canonical()
            sc = self.scalar(c.type)
            if t.kind == T.POINTER:
                if inner['ints'] - {0}:
                    return dict(_empty(), unknown=['a number turned into a pointer'])
                if 0 in inner['ints']:
                    inner['ints'].discard(0); inner['null'] = True
                return inner
            if sc and t.kind == T.BOOL:
                if inner['ints'] and not (inner['null'] or inner['errptr'] or inner['addr'] or inner['errno'] or inner['calls'] or inner['unknown']):
                    inner['ints'] = {int(v != 0) for v in inner['ints']}
                    return inner
                if inner['addr'] and not (inner['ints'] or inner['null'] or inner['errptr'] or inner['errno'] or inner['calls'] or inner['unknown'] or inner['bool']):
                    return dict(_empty(), ints={1})
                return dict(_empty(), bool=True)
            if sc:
                if inner['null'] or inner['errptr'] or inner['addr']:
                    return dict(_empty(), unknown=['a pointer turned into a number'])
                inner['ints'] = {_wrap(v, sc[0], sc[1]) for v in inner['ints']}
                if inner['errno'] and not (sc[1] and sc[0] >= 16):
                    inner['errno'] = False; inner['unknown'].append('an error number cut to a narrower or unsigned type')
                return inner
            return inner
        if k == K.INTEGER_LITERAL:
            v = _literal(self._first(c))
            if v is None:
                s['unknown'].append('a number the reader cannot parse')
            else:
                sc = self.scalar(c.type) or (32, True)
                s['ints'].add(_wrap(v, sc[0], sc[1]))
            return s
        if k == K.STRING_LITERAL:
            s['addr'] = True
            return s
        if k == K.DECL_REF_EXPR:
            r = c.referenced
            if r is None:
                s['unknown'].append('a name the parser does not resolve')
            elif r.kind == K.ENUM_CONSTANT_DECL:
                s['ints'].add(r.enum_value)
            elif r.kind == K.FUNCTION_DECL:
                s['addr'] = True
            elif r.kind == K.PARM_DECL:
                s['unknown'].append(f'its own argument `{r.spelling}`')
            elif r.kind == K.VAR_DECL:
                local = r.semantic_parent is not None and r.semantic_parent.kind == K.FUNCTION_DECL and r.storage_class != self.ci.StorageClass.STATIC
                if not local:
                    if r.type.get_canonical().kind in (T.CONSTANTARRAY, T.INCOMPLETEARRAY):
                        s['addr'] = True
                    else:
                        s['unknown'].append(f'the variable `{r.spelling}`')
                else:
                    u = r.get_usr() or r.spelling
                    if r.type.get_canonical().kind in (T.CONSTANTARRAY, T.RECORD):
                        s['unknown'].append(f'the local `{r.spelling}`')
                    elif u in self.dirty or re.search(rb'\b' + re.escape(r.spelling.encode()) + rb'\b', self.asm):
                        s['unknown'].append(f'the local `{r.spelling}`, which is changed in place or through its address')
                    elif u in seen:
                        pass
                    else:
                        srcs = ([self.init[u]] if u in self.init else []) + self.assign.get(u, [])
                        if not srcs:
                            s['unknown'].append(f'the local `{r.spelling}`, which nothing visible sets')
                        for e in srcs:
                            _merge(s, self.value(e, depth + 1, (*seen, u)))
            else:
                s['unknown'].append('a name that is no value')
            return s
        if k == K.UNARY_OPERATOR:
            kids = list(c.get_children())
            op = self._first(c)
            if not kids:
                s['unknown'].append('an expression the parser does not open')
                return s
            if op == '!':
                return dict(_empty(), bool=True)
            if op == '&':
                return self._address(kids[0])
            inner = self.value(kids[0], depth + 1, seen)
            sc = self.scalar(c.type)
            if op in ('-', '~', '+') and sc and not (inner['null'] or inner['errptr'] or inner['addr'] or inner['errno'] or inner['bool'] or inner['calls'] or inner['unknown']):
                f = {'-': lambda v: -v, '~': lambda v: ~v, '+': lambda v: v}[op]
                inner['ints'] = {_wrap(f(v), sc[0], sc[1]) for v in inner['ints']}
                return inner
            if op == '-' and inner['calls'] and not inner['unknown']:
                return dict(_empty(), unknown=['the negative of what a function returns'])
            return dict(_empty(), unknown=['a computed value'])
        if k == K.BINARY_OPERATOR:
            kids = list(c.get_children())
            op = self._op(c, kids) if len(kids) == 2 else ''
            if op in ('==', '!=', '<', '>', '<=', '>=', '&&', '||'):
                return dict(_empty(), bool=True)
            if op == ',' and len(kids) == 2:
                return self.value(kids[1], depth + 1, seen)
            if op == '=' and len(kids) == 2:
                return self.value(kids[1], depth + 1, seen)
            if len(kids) == 2 and op in ('+', '-', '*', '|', '&', '^', '<<', '>>'):
                a, b = self.value(kids[0], depth + 1, seen), self.value(kids[1], depth + 1, seen)
                sc = self.scalar(c.type)
                plain = lambda x: x['ints'] and not (x['null'] or x['errptr'] or x['addr'] or x['errno'] or x['bool'] or x['calls'] or x['unknown'])
                if sc and plain(a) and plain(b) and len(a['ints']) * len(b['ints']) <= 16:
                    f = {'+': lambda x, y: x + y, '-': lambda x, y: x - y, '*': lambda x, y: x * y, '|': lambda x, y: x | y, '&': lambda x, y: x & y, '^': lambda x, y: x ^ y,
                         '<<': lambda x, y: x << y if 0 <= y < 128 else None, '>>': lambda x, y: x >> y if 0 <= y < 128 else None}[op]
                    vals = {f(x, y) for x in a['ints'] for y in b['ints']}
                    if None not in vals:
                        return dict(_empty(), ints={_wrap(v, sc[0], sc[1]) for v in vals})
            return dict(_empty(), unknown=['a computed value'])
        if k == K.CONDITIONAL_OPERATOR:
            kids = list(c.get_children())
            if len(kids) == 3:
                return _merge(self.value(kids[1], depth + 1, seen), self.value(kids[2], depth + 1, seen))
            return dict(_empty(), unknown=['a computed value'])
        if k == K.CALL_EXPR:
            d = c.referenced
            name = d.spelling if d is not None and d.kind == K.FUNCTION_DECL else ''
            args = list(c.get_arguments())
            if name == '__builtin_expect' and args:
                return self.value(args[0], depth + 1, seen)
            if name in ('ERR_PTR', 'ERR_CAST'):
                s['errptr'] = True
                return s
            if name == 'PTR_ERR':
                s['errno'] = True
                return s
            if name == 'PTR_ERR_OR_ZERO':
                s['errno'] = True; s['ints'].add(0)
                return s
            if name in ('IS_ERR', 'IS_ERR_OR_NULL', '__builtin_constant_p'):
                s['bool'] = True
                return s
            if name and not name.startswith('__builtin_'):
                if c.type.get_canonical().kind == T.BOOL:
                    s['bool'] = True
                else:
                    s['calls'].add(name)
                return s
            s['unknown'].append('what a call through a pointer returns' if not name else f'what `{name}` returns')
            return s
        if k == K.CHARACTER_LITERAL:
            t = self._first(c)
            if len(t) == 3 and t[0] == t[2] == "'":
                s['ints'].add(ord(t[1]))
            else:
                s['unknown'].append('a character constant')
            return s
        s['unknown'].append({K.MEMBER_REF_EXPR: 'a field of an object', K.ARRAY_SUBSCRIPT_EXPR: 'an element of an array'}.get(k, 'a computed value'))
        return s

    def _address(self, c):
        """`&x`: a real address (never NULL) when x is a variable of the kernel itself or a part of one reached without following a pointer."""
        K = self.K
        s = _empty()
        for _ in range(12):
            if c.kind in (K.PAREN_EXPR, K.UNEXPOSED_EXPR):
                kids = [x for x in c.get_children() if x.kind.is_expression()]
                if len(kids) != 1:
                    break
                c = kids[0]
            elif c.kind == K.DECL_REF_EXPR:
                r = c.referenced
                if r is not None and r.kind in (K.VAR_DECL, K.FUNCTION_DECL):
                    s['addr'] = True
                    return s
                break
            elif c.kind == K.MEMBER_REF_EXPR:
                kids = [x for x in c.get_children() if x.kind.is_expression()]
                if len(kids) != 1 or b'->' in self._text(c)[len(self._text(kids[0])):][:4]:
                    break
                c = kids[0]
            elif c.kind == K.ARRAY_SUBSCRIPT_EXPR:
                kids = [x for x in c.get_children() if x.kind.is_expression()]
                if not kids:
                    break
                base = kids[0]
                while base.kind in (K.PAREN_EXPR, K.UNEXPOSED_EXPR):
                    inner = [x for x in base.get_children() if x.kind.is_expression()]
                    if len(inner) != 1:
                        break
                    base = inner[0]
                if base.type.get_canonical().kind not in (self.T.CONSTANTARRAY, self.T.INCOMPLETEARRAY):
                    break
                c = base
            else:
                break
        s['unknown'].append('the address of something reached through a pointer')
        return s


def ast_unit(corpus, row, want):
    """Read one unit with the compiler's parser. `want`: {(file, name, line): key} of the functions the census keeps
    under this unit. Returns {key: dict(calls {name: [line]}, indirect [line], asm [line], rets [(line, set)], void)}.
    Lines are lines of the original file."""
    from . import census
    import clang.cindex as ci
    K = ci.CursorKind
    src = census.load_i(corpus, row['i'])
    lines = census.LineMap(src)
    tu = ci.Index.create().parse('unit.i', args=['-x', 'cpp-output', *census.parse_flags(row['flags']), '-Wno-everything'],
                                 unsaved_files=[('unit.i', src.decode('utf8', 'surrogateescape'))])
    out = {}
    for cur in tu.cursor.get_children():
        if cur.kind != K.FUNCTION_DECL or not cur.is_definition():
            continue
        f, line = lines.origin(cur.extent.start.line)
        f = posixpath.normpath(f.replace('/k/linux-7.3.8/', ''))
        key = want.get((f, cur.spelling, line))
        if key is None or key in out:
            continue
        try:
            out[key] = _ast_function(cur, src, lines, f, census, ci)
        except Exception as e:      # one odd function is said, the unit goes on
            out[key] = dict(calls={}, indirect=[], asm=[], rets=[], unreadable=f'{type(e).__name__}: {e}'[:160])
    return out


def _where(lines, f, c):
    g, n = lines.origin(c.extent.start.line)
    g = posixpath.normpath(g.replace('/k/linux-7.3.8/', ''))
    return n if g == f else [g, n]


def _ast_function(fn, src, lines, f, census, ci):
    K = ci.CursorKind
    calls, indirect, asm, rets = {}, [], [], []
    r = Returns(fn, src, census, ci)
    rt = fn.result_type.get_canonical()
    sc = census.scalar(fn.result_type)
    # A function named in `__attribute__((cleanup(fn)))` is called when the variable leaves its scope (guard(), __free()):
    # the tree has no call for it, the text has its name.
    body = src[fn.extent.start.offset:fn.extent.end.offset]
    if b'cleanup' in body:
        for m in _CLEANUP.finditer(body):
            g, n = lines.origin(fn.extent.start.line + body[:m.start()].count(b'\n'))
            g = posixpath.normpath(g.replace('/k/linux-7.3.8/', ''))
            at = calls.setdefault(m.group(1).decode(), [])
            if len(at) < 4:
                at.append(n if g == f else [g, n])
    for c in fn.walk_preorder():
        k = c.kind
        if k == K.CALL_EXPR:
            d = c.referenced
            if d is None or d.kind != K.FUNCTION_DECL:
                if len(indirect) < 6:
                    indirect.append(_where(lines, f, c))
            elif not d.spelling.startswith('__builtin_'):
                at = calls.setdefault(d.spelling, [])
                if len(at) < 4:
                    at.append(_where(lines, f, c))
        elif k in (K.ASM_STMT, K.MS_ASM_STMT):
            if len(asm) < 6:
                asm.append(_where(lines, f, c))
        elif k == K.RETURN_STMT:
            kids = [x for x in c.get_children() if x.kind.is_expression()]
            if not kids:
                continue
            v = r.value(kids[0])
            if rt.kind == ci.TypeKind.POINTER:
                if 0 in v['ints']:
                    v['ints'].discard(0); v['null'] = True
                if v['ints']:
                    v = dict(_empty(), unknown=['a number turned into a pointer'])
            elif rt.kind == ci.TypeKind.BOOL:
                if v['ints'] and not (v['unknown'] or v['calls'] or v['null'] or v['errptr'] or v['addr'] or v['errno']):
                    v = dict(_empty(), ints={int(x != 0) for x in v['ints']}, bool=v['bool'])
                else:
                    v = dict(_empty(), bool=True)
            elif sc:
                v['ints'] = {_wrap(x, sc[0], sc[1]) for x in v['ints']}
            rets.append((_where(lines, f, c), dict(v, ints=sorted(v['ints']), calls=sorted(v['calls']))))
    return dict(calls=calls, indirect=indirect, asm=asm, rets=rets[:40], more_returns=max(0, len(rets) - 40))


# ---- one card ---------------------------------------------------------------------------------------------------------
def answer(a, why, proof=(), source='code'):
    return dict(answer=a, why=why, proof=[list(p) for p in proof][:6], source=source)


def card(rec, text=None, ast=None):
    """The card of one function from what the census (`rec`), the text as written (`text_facts`) and the syntax tree
    (`ast_unit`) say about it alone. What needs other functions (does something it calls sleep? what does a called
    function return?) is filled in by `close`. Every answer: dict(answer, why, proof, source)."""
    f = rec['file']
    c = dict(key=rec.get('key') or f"{f}::{rec['name']}", name=rec['name'], file=f, line=rec['line'], static=bool(rec.get('static')), v=VERSION)
    text = text or {}
    ast = ast or {}
    calls = ast.get('calls') or {n: [] for n in rec.get('calls', [])}
    line = lambda w: [f, w, ''] if isinstance(w, int) else [w[0], w[1], '']
    c['calls'] = {n: [line(w)[:2] for w in at] for n, at in sorted(calls.items())}
    c['indirect'] = [line(w)[:2] for w in ast.get('indirect', [])] or ([[f, rec['line']]] if rec.get('indirect') and not ast else [])
    c['asm'] = [line(w)[:2] for w in ast.get('asm', [])]
    # --- may it sleep? (its own text; `close` adds what it calls)
    sl = [s for s in text.get('sleeps', []) if not s.get('cond')]
    gfp = [g for g in text.get('gfp', []) if g['sleeps']]
    if sl:
        c['sleeps'] = answer('yes', f"`{sl[0]['name']}`: {sl[0]['why']}", [s['proof'] for s in sl])
    elif gfp:
        c['sleeps'] = answer('yes', f"allocates with `{gfp[0]['name']}`, which may wait for memory", [g['proof'] for g in gfp])
    else:
        c['sleeps'] = answer('unknown', 'nothing in its own text sleeps; what it calls is not looked at yet')
    c['sleeps_if'] = [dict(why=s['why'], proof=s['proof']) for s in text.get('sleeps', []) if s.get('cond')]
    # --- what state it expects from its caller
    c['expects'] = [dict(what=a['why'], on=a.get('on', ''), name=a['name'], proof=a['proof'], source='code') for a in text.get('asserts', [])
                    if a['name'] not in ('in_interrupt', 'in_hardirq', 'in_softirq', 'in_serving_softirq', 'in_nmi', 'in_task', 'in_atomic', 'irqs_disabled', 'preemptible', 'in_irq')]
    c['reads_context'] = [dict(name=a['name'], proof=a['proof']) for a in text.get('asserts', []) if a['name'] in ('in_interrupt', 'in_hardirq', 'in_softirq', 'in_serving_softirq',
                                                                                                                 'in_nmi', 'in_task', 'in_atomic', 'irqs_disabled', 'preemptible', 'in_irq')]
    doc = text.get('doc')
    if doc:
        c['doc'] = dict(kind=doc['kind'], at=[f, doc['first']], summary=doc['summary'], stale=doc['stale'],
                        **{k: doc[k] for k in ('params', 'sections', 'undocumented') if doc.get(k)}, mentions=doc['mentions'][:8])
        if 'Context' in doc['sections']:
            t, no = doc['sections']['Context']
            c['expects'].append(dict(what='its comment says: ' + t, on='', name='Context:', proof=[f, no, t[:150]], source='doc' + (', which may be stale' if doc['stale'] else '')))
    # --- locks
    ops = text.get('locks', [])
    c['locks'] = [dict(name=o['name'], kind=o['kind'], what=o['what'], on=o['on'], proof=o['proof']) for o in ops]
    by = {}
    for o in ops:
        t = by.setdefault(o['kind'], [0, 0, 0])
        t[{'take': 0, 'release': 1, 'try': 2}[o['what']]] += 1
    c['lock_balance'] = {k: dict(takes=t[0], releases=t[1], tries=t[2]) for k, t in sorted(by.items())}
    uneven = [k for k, t in by.items() if t[0] > t[1] or (t[1] > t[0] + t[2])]
    guards = [n for n in text.get('notes', []) if n['name'] in ('guard', 'scoped_guard', 'scoped_cond_guard')]
    if not ops and not guards:
        c['leaves_locked'] = answer('no', 'its own text takes and releases no lock') if text else answer('unknown', 'no source text for this function')
    elif uneven:
        c['leaves_locked'] = answer('unknown', 'it takes or releases unevenly (' + ', '.join(f"{k}: {by[k][0]} taken, {by[k][1]} released" for k in uneven)
                                    + '): it may return with a lock held or give back one its caller took. Follow every path', [o['proof'] for o in ops if o['kind'] in uneven])
    else:
        c['leaves_locked'] = answer('unknown', 'takes and releases the same number of times, but not every path was followed', [o['proof'] for o in ops])
    c['atomic_inside'] = [o['proof'] for o in ops if o.get('atomic') and o['what'] == 'take'][:4]
    # --- what it returns
    c['returns'] = _returns(rec, ast, f)
    # --- what it changes
    c['writes'] = dict(globals=[g for g in rec.get('writes', []) if not g.startswith('static-local:')], statics=[g[13:] for g in rec.get('writes', []) if g.startswith('static-local:')],
                       through=_first_by(text.get('writes', []), 'param'), outside=sorted(rec.get('externs', []))[:60])
    # --- what it depends on besides its arguments
    dep = {}
    for n in text.get('nondet', []):
        dep.setdefault(n['kind'], []).append(dict(name=n['name'], proof=n['proof']))
    c['depends'] = {k: _first_by(v, 'name')[:6] for k, v in sorted(dep.items())}
    if c['asm']:
        c['depends'].setdefault('inline assembly', []).extend(dict(name='asm', proof=[w[0], w[1], '']) for w in c['asm'][:3])
    # --- configuration
    c['config'] = text.get('config', [])
    if text.get('dead'):
        c['configured_out'] = text['dead']
    # --- lines that trip a translator
    c['traps'] = [dict(name=n['name'], group=n['group'], note=n['note'], proof=n['proof'], **({'defined': n['defined']} if n.get('defined') else {})) for n in _first_by(text.get('notes', []), 'name', 3)]
    if text.get('gotos'):
        c['unwinds'] = dict(gotos=len(text['gotos']), first=[f, text['gotos'][0]])
    c['concurrent'] = sorted({n['group'] for n in text.get('notes', []) if n['group'] in CONCURRENT_GROUPS} | {o['kind'] for o in ops})
    c['blockers'] = sorted({BLOCKERS[k] for k in c['depends'] if k in BLOCKERS})
    if not text:
        c['no_text'] = True
    if ast.get('unreadable'):
        c['unreadable'] = ast['unreadable']
    return c


def _first_by(rows, key, each=1):
    seen, out = {}, []
    for r in rows:
        n = seen.get(r[key], 0)
        if n < each:
            seen[r[key]] = n + 1
            out.append(r)
    return out


def _returns(rec, ast, f):
    """What the function returns, as a set with the lines that return each kind."""
    kind = rec['ret']['kind']
    if kind == 'void':
        return dict(kind='void', known=True, text='nothing')
    rets = ast.get('rets')
    if rets is None:
        return dict(kind=kind, known=False, text='unknown: the syntax tree of its unit was not read', unknown=['not read'])
    total = _empty()
    lines = {}
    for w, v in rets:
        p = [f, w] if isinstance(w, int) else list(w)
        _merge(total, dict(v, ints=set(v['ints']), calls=set(v['calls'])))
        for tag in ([str(x) for x in v['ints']] + [t for t in ('null', 'errptr', 'errno', 'bool', 'addr') if v[t]] + ['call ' + n for n in v['calls']] + ['? ' + u for u in v['unknown']]):
            lines.setdefault(tag, [])
            if len(lines[tag]) < 3:
                lines[tag].append(p)
    if ast.get('more_returns'):
        total['unknown'].append('more return statements than were read')
    if kind == 'bool':
        total['bool'] = total['bool'] or bool(total['calls']); total['calls'] = set()
    out = dict(kind=kind, bits=rec['ret'].get('bits', 64), signed=bool(rec['ret'].get('signed')), ints=sorted(total['ints']), null=total['null'], errptr=total['errptr'],
               errno=total['errno'], bool=total['bool'], addr=total['addr'], calls=sorted(total['calls']), unknown=total['unknown'], lines=lines, statements=len(rets))
    if not rets and not rec.get('asm'):
        out['unknown'] = ['it has no return statement with a value']
    out['known'] = not out['unknown'] and not out['calls'] and len(out['ints']) <= UNKNOWN_CAP
    return out


# ---- across functions ---------------------------------------------------------------------------------------------------
HARMLESS = {'memcpy', 'memset', 'memmove', 'memcmp', 'strlen', 'strnlen', 'strcmp', 'strncmp', 'strchr', 'strrchr', 'memchr', 'strcpy', 'strcat', 'bcmp', 'strscpy',
            'sized_strscpy', 'strnchr', 'strstr', 'strsep', 'strspn', 'strcspn', 'memscan', 'memchr_inv', '__memcpy', '__memset', '__memmove', 'strncpy', 'strlcat', 'strncat',
            'strcasecmp', 'strncasecmp', 'skip_spaces', 'strim', 'memzero_explicit', '__fortify_panic', 'fortify_panic', 'panic', '__stack_chk_fail', '_printk', 'printk',
            '__warn_printk', 'dump_stack', '__ubsan_handle_out_of_bounds', '__warn', 'warn_slowpath_fmt', '__list_add_valid_or_report', '__list_del_entry_valid_or_report',
            'sprintf', 'snprintf', 'scnprintf', 'vsnprintf', 'vscnprintf', 'vsprintf', 'sscanf', 'kstrtoint', 'kstrtouint', 'kstrtoull', 'kstrtoll', 'kstrtoul', 'kstrtol',
            'kstrtobool', '_kstrtoul', '_kstrtol', 'simple_strtoul', 'simple_strtol', 'simple_strtoull', 'simple_strtoll', 'sort', 'bsearch', 'hex_to_bin', 'hex2bin',
            'bin2hex', 'hex_dump_to_buffer', 'crc32_le', 'crc32_be', 'crc16', '__sw_hweight8', '__sw_hweight16', '__sw_hweight32', '__sw_hweight64', '_find_first_bit',
            '_find_next_bit', '_find_first_zero_bit', '_find_next_zero_bit', '_find_last_bit', '__bitmap_weight', '__bitmap_and', '__bitmap_or', '__bitmap_equal',
            'int_sqrt', 'int_pow', 'gcd', 'lcm', '__udivti3', '__umodti3', '__divti3', '__modti3', 'ERR_PTR', 'PTR_ERR', 'IS_ERR', 'IS_ERR_OR_NULL', 'ERR_CAST'}


def close(cards):
    """Fill in what needs other functions. `cards`: {key: card}. Changes them in place and returns counts.

    May it sleep: yes only by its own text. No if every function it calls is one of this build, none of them is yes or
    unknown, and it calls nothing through a pointer and has no inline assembly (whatever sleeps ends in the scheduler,
    which is reached by a call, a pointer or assembly). Otherwise unknown, with the reason that says most.
    What it returns: a `return f(...)` takes what f returns, when that is known."""
    by_name = {}
    for k, c in cards.items():
        by_name.setdefault(c['name'], []).append(k)

    def targets(c, name):
        ks = by_name.get(name, [])
        same = [k for k in ks if cards[k]['file'] == c['file']]
        return same or ks

    # 1. sleeps: yes is what the function's own text shows. That something it calls may sleep is not yet a yes for it: whether
    # that path is taken depends on arguments and state (printk reaches cond_resched(), and is called with interrupts off
    # all over the kernel). It is said as the reason of an unknown, with both lines.
    yes = {k for k, c in cards.items() if c['sleeps']['answer'] == 'yes'}
    via = {}
    for k, c in cards.items():
        if k in yes:
            continue
        for n in c['calls']:
            ts = targets(c, n)
            if ts and n not in HARMLESS and all(t in yes for t in ts):
                inner = cards[ts[0]]['sleeps']
                at = c['calls'][n] or [[c['file'], c['line']]]
                via[k] = (f"it calls `{n}`, whose own text may sleep ({inner['why']}); whether that path is taken here was not followed",
                          [[at[0][0], at[0][1], f'calls {n}()'], *inner['proof'][:2]])
                break
    # 2. sleeps: no is what is left when everything it calls is known and none of it sleeps
    maybe = set()
    reason = {}
    for k, c in cards.items():
        if k in yes:
            continue
        if c.get('no_text'):
            reason[k] = 'the text of its file is not in the source pack'
        elif c['indirect']:
            reason[k] = ('it calls through a pointer', [[*c['indirect'][0], 'a call through a pointer']])
        elif c['asm'] and not c.get('trap_asm'):
            reason[k] = ('it contains inline assembly, which can call or wait unseen', [[*c['asm'][0], 'inline assembly']])
        elif c['sleeps_if']:
            reason[k] = ('it may sleep when a condition holds', [c['sleeps_if'][0]['proof']])
        else:
            maybe.add(k)
    changed = True
    while changed:
        changed = False
        for k in list(maybe):
            c = cards[k]
            for n in c['calls']:
                if n in HARMLESS or n.startswith('__builtin_'):
                    continue
                ts = targets(c, n)
                if not ts:
                    reason[k] = (f'it calls `{n}`, whose body is not in this build', [[*(c['calls'][n] or [[c['file'], c['line']]])[0], f'calls {n}()']])
                elif not all(t in maybe for t in ts):
                    bad = next(t for t in ts if t not in maybe)
                    r = reason.get(bad)
                    reason[k] = (f"it calls `{n}`, of which it is not known ({r[0] if isinstance(r, tuple) else r or 'see its card'})",
                                 [[*(c['calls'][n] or [[c['file'], c['line']]])[0], f'calls {n}()']])
                else:
                    continue
                maybe.discard(k); changed = True
                break
    for k in maybe:
        c = cards[k]
        names = sorted(n for n in c['calls'] if n not in HARMLESS)
        c['sleeps'] = answer('no', 'it calls nothing' if not c['calls'] else 'everything it calls is in this build and none of it can sleep: ' + ', '.join(names[:12]) + (' ...' if len(names) > 12 else ''),
                             [[c['file'], c['line'], 'the whole function']])
    for k, r in reason.items():
        if k not in yes:
            why, proof = via.get(k) or (r if isinstance(r, tuple) else (r, []))
            cards[k]['sleeps'] = answer('unknown', why, proof)
    # 3. returns: follow `return f(...)`
    memo = {}

    def resolved(k, depth=0, seen=()):
        if k in memo:
            return memo[k]
        r = cards[k]['returns']
        if r.get('kind') == 'void' or 'ints' not in r:
            return None
        s = dict(ints=set(r['ints']), null=r['null'], errptr=r['errptr'], errno=r['errno'], bool=r['bool'], addr=r['addr'], unknown=list(r['unknown']))
        for n in r['calls']:
            ts = targets(cards[k], n)
            if not ts or depth > 5:
                s['unknown'].append(f'what `{n}` returns')
                continue
            for t in ts:
                if t in seen or t == k:
                    continue      # a function that returns what it returned before adds no new value
                inner = resolved(t, depth + 1, (*seen, k))
                if inner is None:
                    s['unknown'].append(f'what `{n}` returns')
                    continue
                kind, ik = r['kind'], cards[t]['returns']['kind']
                if kind != ik and 'ptr' in (kind, ik):
                    s['unknown'].append(f'what `{n}` returns, turned between a pointer and a number')
                    continue
                s['ints'] |= inner['ints']
                for f in ('null', 'errptr', 'errno', 'bool', 'addr'):
                    s[f] = s[f] or inner[f]
                s['unknown'] += [u for u in inner['unknown'] if u not in s['unknown']]
        if not seen:
            memo[k] = s
        return s

    known = 0
    for k, c in cards.items():
        r = c['returns']
        if 'ints' not in r:
            known += bool(r.get('known'))
            continue
        s = resolved(k)
        if r['calls']:
            r['through'] = r['calls']
        r.update(ints=sorted(s['ints']), null=s['null'], errptr=s['errptr'], errno=s['errno'], bool=s['bool'], addr=s['addr'], unknown=s['unknown'][:6])
        r['known'] = not r['unknown'] and len(r['ints']) <= UNKNOWN_CAP and (bool(r['ints']) or r['null'] or r['errptr'] or r['errno'] or r['bool'] or r['addr'])
        r['text'] = say_returns(r)
        known += r['known']
    for c in cards.values():
        c['unknown'] = [n for n, a in (('may sleep', c['sleeps']), ('returns with a lock held', c['leaves_locked'])) if a['answer'] == 'unknown'] + \
                       ([] if c['returns'].get('known') else ['what it returns'])
    return dict(functions=len(cards), sleeps_yes=sum(c['sleeps']['answer'] == 'yes' for c in cards.values()), sleeps_no=sum(c['sleeps']['answer'] == 'no' for c in cards.values()),
                returns_known=known)


ERRNO = {1: 'EPERM', 2: 'ENOENT', 3: 'ESRCH', 4: 'EINTR', 5: 'EIO', 6: 'ENXIO', 7: 'E2BIG', 8: 'ENOEXEC', 9: 'EBADF', 10: 'ECHILD', 11: 'EAGAIN', 12: 'ENOMEM', 13: 'EACCES',
         14: 'EFAULT', 16: 'EBUSY', 17: 'EEXIST', 18: 'EXDEV', 19: 'ENODEV', 20: 'ENOTDIR', 21: 'EISDIR', 22: 'EINVAL', 23: 'ENFILE', 24: 'EMFILE', 25: 'ENOTTY', 27: 'EFBIG',
         28: 'ENOSPC', 29: 'ESPIPE', 30: 'EROFS', 31: 'EMLINK', 32: 'EPIPE', 33: 'EDOM', 34: 'ERANGE', 35: 'EDEADLK', 36: 'ENAMETOOLONG', 38: 'ENOSYS', 39: 'ENOTEMPTY',
         40: 'ELOOP', 61: 'ENODATA', 62: 'ETIME', 71: 'EPROTO', 75: 'EOVERFLOW', 84: 'EILSEQ', 95: 'EOPNOTSUPP', 97: 'EAFNOSUPPORT', 105: 'ENOBUFS', 110: 'ETIMEDOUT',
         114: 'EALREADY', 115: 'EINPROGRESS', 116: 'ESTALE', 122: 'EDQUOT', 125: 'ECANCELED', 512: 'ERESTARTSYS', 513: 'ERESTARTNOINTR', 514: 'ERESTARTNOHAND',
         515: 'ENOIOCTLCMD', 516: 'ERESTART_RESTARTBLOCK', 517: 'EPROBE_DEFER', 524: 'ENOTSUPP'}


def _number(v, bits=64):
    """A returned number in words: an error number by its name, also where it sits in an unsigned type."""
    if v < 0 and -v in ERRNO:
        return f'-{ERRNO[-v]} ({v})'
    if v > (1 << bits) - 4096 and (1 << bits) - v in ERRNO:
        return f'-{ERRNO[(1 << bits) - v]} ({v - (1 << bits)}, in an unsigned type: {v:#x})'
    return str(v)


def say_returns(r):
    """One line of words for what a function returns."""
    if r.get('kind') == 'void':
        return 'nothing'
    if 'ints' not in r:
        return r.get('text', 'unknown')
    parts = []
    if r['kind'] == 'ptr':
        parts += ['NULL'] if r['null'] else []
        parts += ['an error pointer'] if r['errptr'] else []
        parts += ['the address of a kernel object (never NULL)'] if r['addr'] else []
    else:
        parts += [_number(v, r.get('bits', 64)) for v in r['ints']]
        parts += ['0 or 1 (the result of a comparison)'] if r['bool'] and not {0, 1} <= set(r['ints']) else []
        parts += ['a negative error number taken from an error pointer'] if r['errno'] else []
    if r['unknown']:
        parts.append('and what could not be followed: ' + '; '.join(r['unknown'][:3]))
    return ', '.join(parts) if parts else 'unknown'


def convention(c):
    """How a stand-in for this function may answer in a test, or None when its own code does not settle that.
    dict(ints=[...], errno=bool) for a number; dict(null=bool, err=bool, obj=bool) for a pointer. Only from `code`."""
    r = c.get('returns') or {}
    if not r.get('known') or 'ints' not in r:
        return None
    if r['kind'] == 'ptr':
        if r['ints']:
            return None
        return dict(null=bool(r['null']), err=bool(r['errptr']), obj=bool(r['addr']))
    if r['kind'] not in ('int', 'bool') or r['null'] or r['errptr'] or r['addr']:
        return None
    ints = set(r['ints']) | ({0, 1} if r['bool'] else set())
    if not ints and not r['errno']:
        return None
    return dict(ints=sorted(ints), errno=bool(r['errno']))


# ---- the whole corpus -----------------------------------------------------------------------------------------------------
def headers(tarball, have=()):
    """{file: text} of the kernel's headers from the source archive the corpus was built from: the files in which only
    macros live are not in the source pack (it keeps files with functions), and most interfaces of NOTES are macros."""
    import tarfile
    out = {}
    try:
        with tarfile.open(tarball, 'r:*') as tar:
            for m in tar:
                name = m.name.split('/', 1)[-1]
                if m.isfile() and name.endswith('.h') and name.startswith(('include/', 'arch/x86/include/')) and name not in have:
                    out[name] = tar.extractfile(m).read().decode('utf8', 'replace')
    except (OSError, tarfile.TarError):
        return {}
    return out


def _unit(args):
    corpus, row, want = args
    try:
        return row['obj'], ast_unit(corpus, row, want), None
    except Exception as e:
        return row['obj'], {}, f'{type(e).__name__}: {e}'[:200]


def build(corpus, jobs=8, only=None, progress=None):
    """Make the card of every function of a corpus and write them beside the census. Returns counts."""
    import multiprocessing as mp
    from compression import zstd
    from . import census
    corpus = Path(corpus)
    fns = census.load(corpus)
    if only:
        pat = re.compile(only)
        fns = [f for f in fns if pat.search(f['key'])]
    rows = {}
    with open(corpus / 'tu.jsonl') as fh:
        for l in fh:
            r = json.loads(l)
            rows[r['obj']] = r
    want = {}
    for f in fns:
        want.setdefault(f['tu'], {})[(f['file'], f['name'], f['line'])] = f['key']
        for old in f.get('was', []):      # a header reached under another spelling of its path: the same function
            want[f['tu']][(old.partition('::')[0], f['name'], f['line'])] = f['key']
    pack_file = corpus / 'src.json.zst'
    pack = json.loads(zstd.decompress(pack_file.read_bytes())) if pack_file.exists() else {}
    config = config_values((corpus / 'config').read_text()) if (corpus / 'config').exists() else None
    kernel = 'linux-7.3.8'
    try:
        kernel = 'linux-' + json.loads((corpus / 'meta.json').read_text())['kernel']
    except (OSError, ValueError, KeyError):
        pass
    more = headers(corpus.parent.parent / 'cache' / (kernel + '.tar.xz'), pack) if pack else {}
    defined = defined_in({**pack, **more}, config) if pack else {}
    for f in fns:      # an interface that is a function of this build is defined where the census found it
        if f['name'] in NOTES and f['name'] not in defined and not f['file'].startswith(('scripts/', 'tools/', 'usr/')):
            defined[f['name']] = (f['file'], f['line'])
    asts, errors = {}, {}
    todo = [(str(corpus), rows[o], w) for o, w in sorted(want.items()) if o in rows]
    with mp.get_context('fork').Pool(jobs) as pool:
        for n, (obj, got, err) in enumerate(pool.imap_unordered(_unit, todo, chunksize=1)):
            asts.update(got)
            if err:
                errors[obj] = err
            if progress and n % 20 == 0:
                progress(n, len(todo))
    cards, split = {}, {}
    for f in fns:
        text = None
        if f['file'] in pack:
            if f['file'] not in split:
                split[f['file']] = pack[f['file']].split('\n')
            text = text_facts(f, split[f['file']], config, defined)
        c = card(f, text, asts.get(f['key']))
        if f.get('trap_only'):
            c['trap_asm'] = True      # its only inline assembly is BUG() or WARN()
        cards[f['key']] = c
    counts = close(cards)
    blob = '\n'.join(json.dumps(c, sort_keys=True, separators=(',', ':')) for c in cards.values()).encode()
    (corpus / FILE).write_bytes(zstd.compress(blob, level=9))
    # The helper processes (28 of them on the owner's machine) must not each hold 35,000 cards: they get two small files.
    rules = {}
    for c in cards.values():
        if not c.get('static') and c['returns'].get('kind') != 'void':
            rules.setdefault(c['name'], []).append([c['file'], convention(c)])
    (corpus / RULES).write_text(json.dumps(dict(v=VERSION, rules=rules), sort_keys=True, separators=(',', ':')))
    (corpus / RETS).write_text(json.dumps(dict(v=VERSION, rets=ret_table(fns)), sort_keys=True, separators=(',', ':')))
    (corpus / TRAPS).write_text(json.dumps(dict(v=VERSION, cards={k: lint_part(c) for k, c in cards.items() if c['traps']}),
                                           sort_keys=True, separators=(',', ':')))
    meta = dict(counts, v=VERSION, unit_errors=len(errors), with_text=sum(not c.get('no_text') for c in cards.values()), with_tree=len(asts),
                with_doc=sum(bool(c.get('doc')) for c in cards.values()), kernel_doc=sum((c.get('doc') or {}).get('kind') == 'kernel-doc' for c in cards.values()),
                stale_doc=sum(bool((c.get('doc') or {}).get('stale')) for c in cards.values()), conventions=sum(convention(c) is not None for c in cards.values()),
                notes_defined_here=len(defined), notes=len(NOTES), headers_from_the_archive=len(more), bytes=len(blob))
    (corpus / 'facts-meta.json').write_text(json.dumps(dict(meta, errors=errors), indent=1, sort_keys=True) + '\n')
    return meta


_loaded = {}


class Cards:
    """{key: card} without holding 35,000 parsed cards: the lines stay as they are stored and one is read when asked for."""

    def __init__(self, blob):
        self.raw, self.by_name, self.hot = {}, {}, {}
        for line in blob.split(b'\n'):
            if line:
                c = json.loads(line)
                self.raw[c['key']] = line
                self.by_name.setdefault(c['name'], []).append(c['key'])

    def __len__(self):
        return len(self.raw)

    def __iter__(self):
        return iter(self.raw)

    def __contains__(self, k):
        return k in self.raw

    def __bool__(self):
        return bool(self.raw)

    def __getitem__(self, k):
        c = self.hot.get(k)
        if c is None:
            c = json.loads(self.raw[k])
            if len(self.hot) > 4000:
                self.hot.clear()
            self.hot[k] = c
        return c

    def get(self, k, default=None):
        return self[k] if k in self.raw else default

    def keys(self):
        return self.raw.keys()

    def values(self):
        return (json.loads(l) for l in self.raw.values())

    def items(self):
        return ((k, json.loads(l)) for k, l in self.raw.items())

    def named(self, name):
        return [self[k] for k in self.by_name.get(name, [])]


def load(corpus):
    """{key: card} of a corpus (a Cards), or {} when `facts build` has not been run for it. Read once per process."""
    p = Path(corpus) / FILE
    k = str(p)
    if k not in _loaded:
        if not p.exists():
            return {}
        from compression import zstd
        _loaded[k] = Cards(zstd.decompress(p.read_bytes()))
    return _loaded[k]


def _small(corpus, name):
    p = Path(corpus) / name
    k = str(p)
    if k not in _loaded:
        try:
            d = json.loads(p.read_text())
            _loaded[k] = d if d.get('v') == VERSION else {}
        except (OSError, ValueError):
            return {}
    return _loaded[k]


def conventions(corpus, names, own_file=''):
    """{name: convention} for those of `names` (functions of other files) whose own code settles what they return.
    Only a function other files can see counts, and a name that two such functions share only if both give the same."""
    rules = _small(corpus, RULES).get('rules') or {}
    out = {}
    for n in names:
        cs = [c for f, c in rules.get(n, []) if f != own_file]
        if cs and all(c is not None and c == cs[0] for c in cs):
            out[n] = cs[0]
    return out


def ret_table(fns):
    """{function name: bits its C returns} (0 for void, 8 for bool), only for names whose functions all return the same width."""
    seen = {}
    for f in fns:
        r = f.get('ret') or {}
        k = r.get('kind')
        seen.setdefault(f['name'], set()).add(0 if k == 'void' else 64 if k == 'ptr' else 8 if k == 'bool' or r.get('bool') else r.get('bits', 64) if k == 'int' else -1)
    return {n: next(iter(w)) for n, w in seen.items() if len(w) == 1 and -1 not in w}


def rets(corpus):
    """The table of return widths of a corpus (the small file), {} without cards."""
    d = _small(corpus, RETS).get('rets')
    if d:
        return d
    # Cards made before this file existed leave it out, and a missing table switched the declaration check off without
    # a word (found 31 Dec 2026: all four known cases passed). The census has all it takes: make it here.
    p = Path(corpus) / RETS
    if (Path(corpus) / TRAPS).exists() and not p.exists():
        from . import census
        t = ret_table(census.load(corpus))
        tmp = p.with_name(p.name + f'.{os.getpid()}.tmp')
        tmp.write_text(json.dumps(dict(v=VERSION, rets=t), sort_keys=True, separators=(',', ':')))
        os.replace(tmp, p)
        _loaded.pop(str(p), None)
        return t
    return {}


def lint_part(c):
    """What the trap checks read of a card."""
    return dict(traps=[dict(name=t['name'], proof=t['proof'][:2] + ['']) for t in c['traps']])


def lint_card(corpus, key):
    """The part of one function's card the trap checks read, from the small file; a card without notes is an empty one. None without cards."""
    d = _small(corpus, TRAPS)
    if not d:
        return None
    return dict(d.get('cards', {}).get(key) or dict(traps=[]), rets=rets(corpus))


def narrow(corpus, contract, own_file=''):
    """The contract with stand-ins that answer only what the function they stand for can return by its own code, or None
    when no stand-in of this contract has such a rule. The contract's name gains `+facts`."""
    w = contract.get('world')
    if not w:
        return None
    conv = conventions(corpus, [s['name'] for s in w['stubs'] if not s.get('quiet') and not s.get('stops')], own_file)
    stubs, n = [], 0
    for s in w['stubs']:
        c = conv.get(s['name'])
        k = s['ret']['kind']
        if c is not None and ((k == 'ptr' and 'null' in c) or (k == 'int' and 'ints' in c and not s['ret'].get('bool'))):
            if k == 'int':
                bits, signed = s['ret']['bits'], s['ret']['signed']
                c = dict(c, ints=sorted({_wrap(v, bits, signed) for v in c['ints']}))
            if k == 'ptr' and not c['obj'] and not c['null'] and not c['err']:
                stubs.append(s)
                continue
            stubs.append(dict(s, ret=dict(s['ret'], conv=c)))
            n += 1
        else:
            stubs.append(s)
    if not n:
        return None
    return dict(contract, variant=contract['variant'].replace('world', 'world+facts', 1), facts=n, world=dict(w, stubs=stubs))


# ---- for the translator ---------------------------------------------------------------------------------------------------
def _at(p, own=''):
    return f'{p[0]}:{p[1]}' if p[0] != own else f'line {p[1]}'


def _helper_cards(c, cards, helpers=None):
    """The cards of the static helpers that are translated together with a function: those the request shows whole
    (`helpers`: their names, from context.gather), or else the static functions it calls, three calls deep."""
    def pick(name, near):
        cs = [x for x in _named(cards, name) if x.get('static')]
        same = [x for x in cs if x['file'] == near]
        return same[0] if same else cs[0] if len(cs) == 1 else None
    out, seen = [], {c['key']}
    if helpers is not None:
        for n in helpers:
            h = pick(n, c['file'])
            if h and h['key'] not in seen:
                seen.add(h['key']); out.append(h)
        return out
    todo = [(c, 0)]
    while todo and len(out) < 40:
        cur, depth = todo.pop(0)
        for n in cur['calls']:
            h = pick(n, cur['file'])
            if h and h['key'] not in seen:
                seen.add(h['key']); out.append(h)
                if depth < 2:
                    todo.append((h, depth + 1))
    return out


def render(c, cards=None, most=14_000, helpers=None):
    """The card as the translator reads it: every line names its proof. `cards`: all cards, for what the called functions
    return and say about themselves, and for the helpers that are translated with it (`helpers`: their names as the
    request shows them; without it the static functions it calls)."""
    f = c['file']
    L = [f"## Facts about `{c['name']}` ({f}:{c['line']})",
         'Read from this build without a model: the function as written, the syntax tree of its unit, and the comment above it. Each fact names the line that proves it. '
         '"unknown" means nothing proved it either way: assume nothing there. Where a fact and the preprocessed code above disagree, the code is right.']
    s = c['sleeps']
    L.append(f"- May sleep: {s['answer']}" + (f" ({s['why']}" + (', ' + _at(s['proof'][0], f) if s['proof'] else '') + ')' if s['why'] else ''))
    for x in c.get('sleeps_if', [])[:2]:
        L.append(f"  - {x['why']}: {_at(x['proof'], f)} `{x['proof'][2]}`")
    for e in c['expects'][:6]:
        L.append(f"- Expects from its caller: {e['what']}" + (f" (`{e['on']}`)" if e.get('on') else '') + f" [{e['source']}, {_at(e['proof'], f)}]")
    if c['locks']:
        L.append('- Locks, in the order of the text: ' + '; '.join(f"{o['what']}s {o['kind']} `{o['name']}({o['on']})` {_at(o['proof'], f)}" for o in c['locks'][:14])
                 + (' ...' if len(c['locks']) > 14 else ''))
        L.append(f"  - Returns with a lock held: {c['leaves_locked']['answer']} ({c['leaves_locked']['why']})")
    r = c['returns']
    if r.get('kind') != 'void':
        L.append(f"- Returns: {r.get('text') or say_returns(r)}" + ('' if r.get('known') else '  [not all of it is known]'))
        rows = []
        for tag, at in list(r.get('lines', {}).items())[:14]:
            label = {'null': 'NULL', 'errptr': 'an error pointer', 'errno': 'an error number from an error pointer', 'bool': '0 or 1', 'addr': 'an address'}.get(tag, tag)
            if tag.lstrip('-').isdigit():
                label = _number(int(tag), r.get('bits', 64)).split(' (')[0]
            elif tag.startswith('call '):
                label = f'what `{tag[5:]}` returns'
            elif tag.startswith('? '):
                label = 'not followed (' + tag[2:] + ')' 
            rows.append(f"{label} at " + ', '.join(_at(p, f) for p in at))
        if rows:
            L.append('  - ' + '; '.join(rows))
    w = c['writes']
    wrote = (['the kernel variables ' + ', '.join(f'`{g}`' for g in w['globals'][:10])] if w['globals'] else []) + \
            (['its own static variables ' + ', '.join(f'`{g}`' for g in w['statics'][:6])] if w['statics'] else []) + \
            ([f"memory behind its argument `{x['param']}` ({_at(x['proof'], f)})" for x in w['through'][:6]])
    L.append('- Changes: ' + ('; '.join(wrote) if wrote else 'nothing its own text shows, besides what the functions it calls change'))
    for kind, rows in c['depends'].items():
        L.append(f"- Depends on {kind}: " + ', '.join(f"`{x['name']}` {_at(x['proof'], f)}" for x in rows[:5]))
    if c.get('configured_out'):
        L.append(f"- {c['configured_out']} line(s) of its text are under a conditional that is off in this build: they are not part of the function here, and nothing above is read from them")
    if c['config']:
        L.append('- Shaped by the configuration: ' + '; '.join(f"`{x['option']}`" + (f" (here: {x['here']})" if 'here' in x else '') + f" {x['how']}, {_at(x['proof'], f)}" for x in c['config'][:8]))
    if c['traps']:
        L.append('- Lines that are easy to translate wrongly (the notes are written by hand; the code wins):')
        seen = {}
        for t in c['traps']:
            seen.setdefault(t['name'], []).append(t)
        for name, ts in list(seen.items())[:24]:
            t = ts[0]
            L.append(f"  - `{name}` at " + ', '.join(_at(x['proof'], f) for x in ts) + f": {t['note']}" + (f" [defined {t['defined'][0]}:{t['defined'][1]}]" if t.get('defined') else ''))
    if cards:
        # The helpers are the translator's work too, and most traps sit there: `migrate_enable` is one line, and the
        # preempt_enable() that 21 translations got wrong stands two helpers down, in a guard's cleanup function.
        rows, said = [], {t['name'] for t in c['traps']}
        for h in _helper_cards(c, cards, helpers):
            new = {}
            for t in h['traps']:
                if t['name'] not in said:
                    new.setdefault(t['name'], t)
            for name, t in new.items():
                said.add(name)
                rows.append(f"  - in `{h['name']}` ({t['proof'][0]}:{t['proof'][1]}) `{name}`: {t['note']}")
        if rows:
            L.append('- In the helpers you translate with it, the same kind of lines:')
            L += rows[:16] + ([f'  - ... and {len(rows) - 16} more: see facts.txt in the folder'] if len(rows) > 16 and most < 10 ** 8 else rows[16:])
    if c.get('unwinds'):
        L.append(f"- Leaves through `goto` labels ({c['unwinds']['gotos']} jumps, first at line {c['unwinds']['first'][1]}): the order in which locks are released and memory is freed on each way out is part of the behaviour")
    if c['concurrent']:
        L.append('- Written for several processors (' + ', '.join(c['concurrent']) + '): a test on one thread cannot see whether these are kept, so keep every one of them as the C has it')
    d = c.get('doc')
    if d:
        L.append(f"- Its comment ({d['kind']}, {f}:{d['at'][1]})" + (': "' + d['summary'] + '"' if d.get('summary') else '') +
                 (' STALE? ' + '; '.join(d['stale']) if d['stale'] else ''))
        for title, (text, no) in (d.get('sections') or {}).items():
            L.append(f"  - {title} (line {no}): {text}")
    if cards:
        rows = []
        for n in c['calls']:
            own = cards.get(f'{f}::{n}')
            cs = [own] if own else _named(cards, n)
            if len(cs) != 1 or n in HARMLESS:
                continue
            t = cs[0]
            bits = []
            if t['returns'].get('known') and t['returns'].get('kind') != 'void':
                bits.append('returns ' + (t['returns'].get('text') or say_returns(t['returns'])))
            sec = (t.get('doc') or {}).get('sections') or {}
            if 'Return' in sec and not (t['doc'].get('stale')):
                bits.append(f"its comment says: \"{sec['Return'][0][:220]}\"")
            if t['sleeps']['answer'] == 'yes':
                bits.append('may sleep')
            if bits:
                rows.append(f"  - `{n}` ({t['file']}:{t['line']}): " + '; '.join(bits))
        if rows:
            L.append('- What the functions it calls say about themselves:')
            L += rows[:30]
    if c.get('unknown'):
        L.append('- Not proven either way: ' + ', '.join(c['unknown']))
    out = '\n'.join(L)
    return out if len(out) <= most else out[:most].rsplit('\n', 1)[0] + '\n- (cut here: the whole card is in facts.txt of the folder)'


_names = {}


def _named(cards, name):
    if hasattr(cards, 'named'):
        return cards.named(name)
    by = _names.get(id(cards))
    if by is None:
        by = {}
        for c in cards.values():
            by.setdefault(c['name'], []).append(c)
        _names.clear(); _names[id(cards)] = by
    return by.get(name, [])


# ---- trap checks: reading a translation without running it ------------------------------------------------------------
# Each check names the fact it rests on. A check only fires on a proven fact; an unknown fact refuses nothing.
# Instructions the test writes down like a call. Only as the instruction itself: `{out}` and `in(reg)` are operands.
RECORDED = re.compile(r'(?:^|[;\n])\s*(?:lock\s+|rep\s+)?(cli|sti|hlt|rdmsr|wrmsr|rdpmc|rdtscp?|cpuid|in[bwl]?|out[bwl]?|invlpg|wbinvd|invd|clts|swapgs|lgdt|lidt|xsetbv)\b'
                      r'|(?:^|[;\n])\s*mov\w*\s[^;\n]*%?\bcr\d')
USER_COPY = ('copy_from_user', 'copy_to_user', '_copy_from_user', '_copy_to_user', '__copy_from_user', '__copy_to_user', 'clear_user')


def _proof_of(c, *names):
    return next((_at(t['proof']) for t in c.get('traps', []) if t['name'] in names), '')


def _check_usercopy(c, rust, src, pre):
    """The C uses the number of bytes a user copy left over; the translation calls it as a statement and drops the result."""
    for u in sorted({t['name'] for t in c.get('traps', [])} & set(USER_COPY)):
        if re.search(r'(?m)^\s*' + re.escape(u) + r'\s*\([^;]*\)\s*;', src) and pre and re.search(r'(?:if\s*\(|=|return|\?|&&|\|\|)[^;{}]*\b_?_?' + re.escape(u.lstrip('_')) + r'\s*\(', pre):
            return f"The C uses what `{u}` returns ({_proof_of(c, u)}): the number of bytes NOT copied. The translation calls it and drops the result."


def _check_unfinished(c, rust, src, pre):
    """A part of the function is a placeholder."""
    if re.search(r'\b(todo|unimplemented)!\s*\(', src):
        return 'The translation contains `todo!()` or `unimplemented!()`: a part of the function is not translated.'


def _check_asm(c, rust, src, pre):
    """An instruction the test writes down like a call (cli, wrmsr, in, out, mov to a control register) in an `asm!` marked
    nomem, readonly or pure: the compiler may then move memory accesses across it or drop it (rule of the request since 0.5.0)."""
    for m in re.finditer(r'asm!\s*\((?:[^()"]|"(?:[^"\\]|\\.)*"|\((?:[^()"]|"(?:[^"\\]|\\.)*"|\([^()]*\))*\))*\)', rust):
        block = m.group(0)
        opts = re.search(r'options\s*\(([^)]*)\)', block)
        text = '\n'.join(re.findall(r'"((?:[^"\\]|\\.)*)"', block)).replace('\\n', '\n')
        hit = RECORDED.search(text)
        if opts and hit and re.search(r'\b(pure|nomem|readonly)\b', opts.group(1)):
            return ('An `asm!` block with an instruction the kernel\'s state depends on (`' + (hit.group(1) or 'mov to or from a control register') + '`) is marked '
                    + ', '.join(re.findall(r'\b(pure|nomem|readonly)\b', opts.group(1))) + ': the compiler may then move memory accesses across it or drop it. Leave those options out.')


_RUST_BITS = dict(bool=8, i8=8, u8=8, i16=16, u16=16, i32=32, u32=32, i64=64, u64=64, isize=64, usize=64, c_int=32, c_uint=32, c_long=64, c_ulong=64, c_char=8, c_uchar=8)
_DECL = re.compile(r'\bfn\s+(\w+)\s*\(([^()]*(?:\([^()]*\)[^()]*)*)\)\s*(?:->\s*([^;{]+?))?\s*;')
_THROUGH = re.compile(r'\blet\s+\w+\s*:\s*(?:unsafe\s+)?(?:extern\s+"[^"]*"\s+)?fn\s*\([^()]*\)\s*->\s*([\w:]+)\s*=\s*(?:\w+::)*transmute(?:::<[^;]*?>)?\s*\(([^;]*)\)\s*;')


def _rust_bits(t):
    t = (t or '').strip()
    if not t:
        return 0
    if t[0] in '*&' or t.startswith('Option<'):
        return 64
    return _RUST_BITS.get(t.split('::')[-1])


def _check_decl(c, rust, src, pre):
    """A C function is declared, or called through a function pointer, with a return type wider than the C gives it. The
    Rust then reads bits of the return register that the C never set: a C `bool` fills 8 bits, an `int` 32, and what
    lies above them is whatever was there. `amd_pmu_disable_event` read a `bool` as i32; with one compilation of the C
    the upper bits happened to be zero and it passed every test, with another 541 of 1,500 answers were wrong (A-MEM3)."""
    table = c.get('rets') or {}
    if not table:
        return None
    text = re.sub(r'//[^\n]*', '', rust)
    for block in re.findall(r'extern\s+"C"\s*\{([^}]*)\}', text):
        for name, args, ret in _DECL.findall(block):
            cb, rb = table.get(name), _rust_bits(ret)
            if cb is None or rb is None or (ret or '').strip() == '!':
                continue
            if rb > cb:
                return (f"`{name}` is declared `-> {ret.strip()}` ({rb} bits), but the C function returns " + ('nothing' if not cb else f'{cb} bits' + (' (a bool or a char)' if cb == 8 else ''))
                        + (". The bits above that are not set by the C. Declare it with the C's own return type and widen the value in the Rust." if cb else
                           ": what the Rust reads as its value is whatever was in the register. Declare it without a return type."))
            if not args.strip() and not ret:
                # declared bare and then called through a pointer type: the type of that pointer is the declaration
                for m in _THROUGH.finditer(text):
                    via = m.group(2)
                    names = {name} | {v for v in re.findall(r'\blet\s+(\w+)\s*=\s*' + re.escape(name) + r'\s+as\b', text)}
                    tb = _rust_bits(m.group(1))
                    if tb is not None and tb > cb and any(re.search(r'\b' + re.escape(n) + r'\b', via) for n in names):
                        return (f"`{name}` is called through a function pointer that returns `{m.group(1)}` ({tb} bits), but the C function returns "
                                + ('nothing' if not cb else f'{cb} bits' + (' (a bool or a char)' if cb == 8 else '')) + ". The bits above that are not set by the C. Give the pointer the C's own return type.")


# The checks in force. To add one for a mistake translators keep making: write `_check_NAME(card, rust, rust without
# comments and text, C after preprocessing)` that returns the words for the translator or None; give it one translation
# it must refuse and one it must let through in anvil/tests/test_facts.py (class Lint); then read it over the verified
# translations (`anvil facts lint`, or evidence/anvil-facts/lint_archive.py on an exported folder, ten seconds) and look
# at every hit. A check that refuses a right translation there is changed or taken out, not switched on.
#
# Taken out that way on 30 December 2026, measured on the 25,643 translations of the release of 26 December:
#   "the C has READ_ONCE and the Rust has no read_volatile": 2 hits, both right (the read stands behind
#       `if (!schedstat_enabled()) return;`, which is `if (1) return;` in this build, and the Rust left the dead part out);
#       4,118 of the translations do use volatile accesses.
#   "the C tests IS_ERR and the Rust never compares with 4095": 3 hits, all right (helpers that return a Rust `Result`
#       where the C returns ERR_PTR; a test whose only use is a message). Error pointers are judged by running.
#   "i8 where the C has char": 19 hits, all `s8` fields of structs, which the function's own text does not show.
#
# Added 30 December 2026: "declared with a wider return type than the C has" (`decl`). Read over the 32,380 stored
# translations of the lab (evidence/anvil-decl): 34,130 declarations compared, 4 hits, every one a wrong declaration
# (one of them a proven wrong result, A-MEM3; in three the extra bits are dropped again or never used). A first form
# that looked at any function pointer type in the file also hit `ctx_resched`, whose call was typed rightly: taken out.
CHECKS = [('usercopy', _check_usercopy), ('unfinished', _check_unfinished), ('asm', _check_asm), ('decl', _check_decl)]


def lint(c, rust, pre=''):
    """Problems a test may not show, read from the Rust text against the card. `pre`: the function after
    preprocessing. Returns [(code, message)]; empty when nothing is wrong. A check fires only on what it can see for
    certain; what it cannot see refuses nothing."""
    src = bare(rust)
    out = []
    for code, check in CHECKS:
        try:
            said = check(c, rust, src, pre)
        except Exception:      # a check that breaks refuses nothing
            said = None
        if said:
            out.append((code, said))
    return out
