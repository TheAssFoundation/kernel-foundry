# Kernel Foundry · What to test next
### A controlled comparison based on DARPA TRACTOR · 18 December 2026

**Decision for the next authorized turn** — Establish a native Rust build before attributing any kernel behavior to a translation method. Then compare the current C2Rust → Foundry approach with generating a safe core directly from a written contract. Keep the same C interface and validation suite for both. Leave promotion on HOLD. This is a proposal outside the live turn queue.

## 1 · Establish what went into the image

1. Keep the existing 7.3.8 configuration `034e36f0…` as an immutable negative control. It lacks CONFIG_RUST. Both recorded native attempts stopped at target parsing. The E4 instruction listings answer a narrower register-use question. The legacy objtool warnings still need an explanation tied to an exact object and image.
2. Pin a separate Rust-enabled 7.3.8 configuration. Save the before/after config diff and use the same new config, native compiler, target-specific core and Kbuild flags for every arm. Rebuild twice in fresh output directories. Keep compiler and objtool streams including empty outputs, .cmd files, targets, object hashes and relocations. Any warning gets its own unresolved entry. Do not credit an unbuilt arm.
3. On int_sqrt, require evidence along the entire chain from source to object to archive member to final symbol. Bind symbol name, translation unit, binding, section, address, size, ELF hash, relocations, link map and build ID. Compare final disassembly against the exact post-objtool object. Allow a changed byte only where a documented relocation or recorded link transformation predicts its value. Test the check against a changed instruction and a same-name symbol from a different unit. An unexplained difference remains open.
4. Keep the historical `cac991dc…` image question separate. A rebuilt ELF can establish a new result. Historical identity requires the exact old artifact or independent verifiable evidence for that claim.

**Stop condition** — If the control does not build cleanly, record the first failure and its repeat. Do not use a host target to improve a kernel score. A public user-space pilot can proceed independently under owner authorization.

## 2 · Use two translation routes and one reference

MIT Lincoln Laboratory's second evaluation describes separate safe internals and ABI wrappers, a shared representation across translation units, and iterative repairs driven by observed mismatches. It reports improved results from generating idiomatic code directly in this round. Kernel Foundry can test whether that observation carries over to no_std code. [Report, pp. 7, 13–17, 103–105](https://github.com/DARPA-TRACTOR-Program/Reports/blob/ec259d56a6bedb3f5374d4c529857515d9a86bb2/Second_TRACTOR_Evaluation_Report.pdf)

| Arm | Input visible to the translator | Output to evaluate |
|---|---|---|
| C | Frozen C revision and toolchain | Captured behavior, layout, exports, writes and error paths |
| Staged | Same C, shared contract and a pinned C2Rust translation | Foundry reconstruction, plus the intermediate translation as a separate artifact |
| Direct | Same C and contract. Hide staged output and its diagnostics. | Checked Rust core, small explicit ABI boundary, documented invariants for any unsafe operation |

Create one machine-readable contract per dependency group. Include integer widths and overflow, conditional macros, configuration, symbol binding, aliasing, lifetime, error values and observable state changes. Group mutually dependent functions together. Save the preprocessor output and mapping to source for each enabled configuration. [Hayroll research](https://homes.cs.washington.edu/~mernst/pubs/c-rust-macros-pldi2026.pdf)

Use each model on **both** routes in fresh sessions. Reverse the route order for the second model. Freeze inputs, time and token limits, compiler and number of repairs. Keep first attempt and repaired results separate. Record all failures. Freeze challenge inputs before translation, disclose that B02 is public, and give reviewers the raw data before revealing each other's decisions. Reviewer agreement is required for sign-off. A failed oracle remains a failure even with agreement.

For num_digits, maintain two separately scored contracts. Preserve the demonstrated C-compatible value 2 at INT_MIN in the parity arm. Require 11 for a signed decimal-width implementation in the corrected arm. Explicitly check INT_MIN+1, zero, both signs around powers of ten and INT_MAX. Preserve the exact C build's arithmetic assumptions. Report changes intended by the contract separately from accidental drift.

## 3 · Calibrate the public harness before scoring anything

[Public corpus](https://github.com/DARPA-TRACTOR-Program/PUBLIC-Test-Corpus/tree/37960ee08a7c644ee66e29855eca33903f702e67) · [published UB index](https://github.com/DARPA-TRACTOR-Program/PUBLIC-Test-Corpus/blob/37960ee08a7c644ee66e29855eca33903f702e67/PUBLIC_VECTORS_UB.md) · [MIT report, pp. 39–44](https://github.com/DARPA-TRACTOR-Program/Reports)

| B02 family | Cases | JSON vectors | UB exclusions | Eligible vectors | Cases with eligible inputs |
|---|---:|---:|---:|---:|---:|
| Synthetic | 42 | 1,112 | 87 | 1,025 | 39 |
| Organic | 44 | 274 | 12 | 262 | 44 |
| Total | 86 | 1,386 | 99 | 1,287 | 83 |

I counted direct test_vectors JSON entries and matched the published exclusions by exact path. The CSV inventory records Git object IDs. The 22 source and vector files in pilot-readback.csv also have independently computed SHA-256 values. I did not download and re-execute every input. The three wholly excluded cases are container_of (1), doubleneg_lib (4) and modeselect_lib (5). **Foundry policy** marks them unscored. Report 83 eligible cases together with all 86 published cases. Never infer a pass from zero eligible inputs.

I reproduced an order-dependent case counter in [the public runner, lines 456–515](https://github.com/DARPA-TRACTOR-Program/PUBLIC-Test-Corpus/blob/37960ee08a7c644ee66e29855eca33903f702e67/tools/test_runner/runtests/orchestrator/run_phases.py#L456-L515). One all-skipped flag survives the previous case. In 24 orderings of a synthetic passing case and the three skipped groups, the original block reported one, two, three or four tested cases, six orders each. Every ordering still contained one passing and ten skipped vectors. Initializing the flag per case produced one tested and three skipped in all 24 orders. The mixed control covered another 120 orders. This isolated result establishes no error in a published team score.

Preserve raw runner output. Independently reduce per-vector records by case and stable vector ID, reject duplicates and gaps, and compare totals under permutation before accepting a run. Score eligible vectors and whole eligible cases separately. The five largest cases supply 567 of 1,287 eligible vectors (44.1%). A vector average alone could hide entire failing cases. Mark compilation failures and missing outcomes explicitly and keep them in the denominator.

## 4 · Pilot on 180 public inputs, then decide

| Case | Public inputs | Additional Foundry check |
|---|---:|---|
| tu_linkage | 170 | Keep per-file statics distinct. Check external binding, private state changes and multiple calls. Record object and linked symbol tables at both optimization levels. |
| lines_in_buffer_lib | 10 | Compare offsets into the original live buffer and pointer table ownership as well as returned string values. Use valid, terminated lines and distinct buffers with repeated contents. |

**One calibration already performed.** I verified six C source files, two headers and CMakeLists against the pinned tu_linkage tree. On a local GCC build, the driver call with arguments `0 5 8 10` gave stack tops 63, 42 and 1 at both -O0 and -O2. The linked executable had three definitions named target at -O0 and two at -O2. The local definition in a.o disappeared while state_a survived. A count of symbols by name cannot establish linked identity. This one C observation earns no Rust or kernel credit.

For the organic case, the C implementation returns entries pointing into its caller's buffer. The public Rust runner copies their contents into owned strings. A translator could copy each line and still match that particular observation. In a separate supplemental test, compare offset and ownership while the source buffer remains live, then release the pointer table according to the C contract. Keep supplemental results out of the public score.

Run the official harness in a disposable environment with the lab's owner controls. Do not grant a privileged host container or the host runtime socket to the agents. Respect pause, Unreal guard, the 8-thread and 31,962 MiB ceilings, and the one-worker rule. Record missing dependencies as blocked. Keep any manual interventions separate from automatic results.

**Decision rule** — Require all 180 eligible outputs, all supplemental contract checks, no unexplained diagnostics, and an independently reviewed ABI boundary before expanding a route to the complete public battery. Compare first-attempt correctness, repaired correctness, unsafe operations inside and outside wrappers, Clippy diagnostics, code size, elapsed time and cost. For a tie, retain the current route unless the direct approach demonstrably reduces unsafe code or repair effort. With only two pilots, use the result to select the next experiment, never to claim superiority across the kernel.

## 5 · Publish comparable numbers

The report summarizes University of Wisconsin at 100% of B02 cases and University of Washington and Intel at 95.3% each. Those figures use the report's convention. The 83-case measure above is Foundry's additional measure. The larger P02 workload used a modified libgit2 project with 375 eligible vectors and allowed a ten-day improvement period. Its aggregate percentages vary between the narrative and Figure 20. Keep those results separate until the definitions can be reconciled. [MIT evaluation, pp. 1–3, 84–86](https://github.com/DARPA-TRACTOR-Program/Reports) · [Intel methodology](https://www.intel.com/content/www/us/en/security/security-practices/blogs/ideas-for-tractor.html)

Public translation performance and kernel speed are independent results. Retain the owner's final qualification plan. After at least 168 hours of VM endurance on the exact qualified build, benchmark CachyOS, upstream Linux and Foundry in that sequence with controlled repeated CPU, memory, scheduler, storage and compilation runs. Save raw results and uncertainty regardless of which kernel wins.

### Reproduction packet

KFT-TRACTOR.zip includes both inventories, the selected-file hash manifest, the order regression, a local linkage receipt and file checksums. With the corpus at the pinned commit, run the following from the extracted packet. The checker verifies both the Git blob ID and SHA-256 before evaluating only the aggregation block on synthetic input.

    sha256sum -c SHA256SUMS
    python3 -I -B check_counts.py /path/to/PUBLIC-Test-Corpus/tools/test_runner/runtests/orchestrator/run_phases.py > replay.json
    cmp replay.json counts-receipt.json

The tu-receipt.json file records the compiler, commands, observable outputs and object hashes. Create O0 and O2 directories in a fresh test_case working copy before replay. Compiler and linker changes can legitimately change the hashes. All scores remain pending. No guest was launched or ledger row added by this packet.
