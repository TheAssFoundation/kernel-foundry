"""Offline reading list. Each check is a Foundry proposal, never a verified observation."""
from typing import NamedTuple


class Method(NamedTuple):
    title: str
    publication: str
    url: str
    check: str


# Stable keys reach receipts. Turns never load external pages.
PAPERS = {
    'tractor': Method('TRACTOR Benchmark for Evaluating C to Rust Translators', 'MIT Lincoln Laboratory · report',
        'https://arxiv.org/abs/2609.25121',
        'Count individual outputs and effects against compiled C. Report excluded or undefined cases separately from passes.'),
    'width': Method('Understanding Integer Overflow in C/C++', 'ICSE 2012',
        'https://llvm.org/pubs/2012-06-08-ICSE-UnderstandingIntegerOverflow.html',
        'Check promotion, effective width and flags before inferring wrap. Keep observed INT_MIN width separate from the corrected decimal contract.'),
    'sactor': Method('SACTOR', 'ACL 2026',
        'https://aclanthology.org/2026.acl-long.28/',
        'Substitute a single Rust export under the same C caller. Compare arguments, return value and every observable write after each rewrite.'),
    'retest': Method('Re-Testing LLM-Based C-to-Rust Translations Against Their Original C', 'Preprint',
        'https://arxiv.org/abs/2611.23839',
        'Reserve cases the repair loop never saw. Change one expected output and check that the comparison actually rejects it.'),
    'c2safer': Method('C2SaferRust', 'Preprint',
        'https://arxiv.org/abs/2501.14257',
        'Limit the change to one dependency group after mechanical conversion. Replay unaffected callers and retain the original on disagreement.'),
    'alias': Method('Aliasing Limits on Translating C to Safe Rust', 'OOPSLA 2023',
        'https://www.cs.usfca.edu/~memre/oopsla23-aliasing-limits.pdf',
        'Distinguish actual aliasing from uncertain analysis. For defined C calls, compare shared and disjoint inputs without assuming exclusive Rust references.'),
    'scylla': Method('Scylla', 'C subset translation',
        'https://arxiv.org/abs/2412.15042',
        'For a valid slice split, test both empty endpoints and every interior cut. Compare the combined result and verify untouched bytes.'),
    'crown': Method('Ownership Guided C to Rust Translation', 'CAV 2023',
        'https://link.springer.com/chapter/10.1007/978-3-031-37709-9_22',
        'Separate owned from borrowed inputs. Compare allocation and release traces on success, allocation failure and early return.'),
    'laertes': Method('Translating C to Safer Rust', 'OOPSLA 2021',
        'https://hardekbc.github.io/files/emre21translating.pdf',
        'Use compiler feedback to narrow raw pointer operations. Report unsafe operations in the ABI wrapper and the inner helper separately.'),
    'unions': Method("To Tag, or Not to Tag", 'ASE 2024',
        'https://arxiv.org/abs/2408.11418',
        'Require evidence for each discriminant and transition before converting a union. Retain the original C boundary layout.'),
    'hayroll': Method('Hayroll', 'PLDI 2026',
        'https://homes.cs.washington.edu/~mernst/pubs/c-rust-macros-pldi2026-abstract.html',
        'Keep configuration and macro provenance. Test enabled and disabled branches and compare operand evaluation counts.'),
    'oxidize': Method('Towards Macro-Aware C-to-Rust Transpilation', 'LCTES 2025 · work in progress',
        'https://antonio.paolillo.be/publications/conferences/lctes25_macros_paper.pdf',
        'Compare selective expansion with preserving the macro. Check short-circuit behavior and side effects under each configuration.'),
    'sel4': Method('Translation Validation for a Verified OS Kernel', 'PLDI 2013',
        'https://sel4.net/Research/pdfs/translation-validation-verified-os-kernel.pdf',
        'Bind each claim to a linked image, symbol, ABI and compiler flags. A matching digest establishes identity only.'),
    'kani': Method('Kani, a model checker for Rust', 'Preprint',
        'https://arxiv.org/abs/2607.01504',
        'Check Rust arithmetic and panic freedom against an independent contract. Report stubs, assumptions and loop bounds. C parity needs separate evidence.'),
    'alive2': Method('Alive2', 'PLDI 2021',
        'https://web.ist.utl.pt/nuno.lopes/pubs/alive2-pldi21.pdf',
        'Compare supported LLVM IR before and after optimization. Record loop bounds and unknowns. Keep this claim separate from source translation.'),
    'r2c2': Method('C-to-Rust Translation Validation at the LLVM IR Level via AI-Assisted Refinement Proof', 'Preprint',
        'https://arxiv.org/abs/2611.18036',
        'Specify the common abstract state and direction of refinement. Require a checked proof before claiming refinement across representations.'),
    'lkmm': Method('Concurrency in the Linux Kernel', 'ASPLOS 2018',
        'https://discovery.ucl.ac.uk/id/eprint/10070727/1/asplos18.pdf',
        'Map synchronization primitives to the Linux kernel memory model and compare allowed litmus outcomes. Leave unmapped operations unresolved.'),
    'perf': Method('Where Does the Performance Go?', 'Preprint',
        'https://arxiv.org/abs/2610.23044',
        'After parity, reproduce a timing difference on the same workload and inspect compiler remarks. Recheck behavior after any optimization.'),
}

# Only questions that can inform the bounded pilot reach a turn.
STAGES = {
    'native': ('width', 'sactor', 'c2safer', 'sel4'),
    'crc16': ('scylla', 'laertes', 'sactor'),
    'crc7_be': ('alias', 'scylla', 'laertes'),
    'convert': ('width', 'retest', 'tractor'),
    'finish': ('retest', 'tractor', 'sel4'),
}


def suggestion(step, turn):
    keys = STAGES[step]
    key = keys[turn % len(keys)]
    return dict(id=key, check=PAPERS[key].check, context_only=True)
