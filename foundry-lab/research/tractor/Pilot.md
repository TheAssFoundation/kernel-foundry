# Two-case pilot · 20 December 2026

All three routes matched the expected 170 `tu_linkage` and 10 `lines_in_buffer_lib` results. The 180 ordered raw observations from each route had identical SHA-256 `e3bda82591cafda5da514c357bc936f51bf18a3f58f546f84bd27a22bfecf977`. The independent inventory includes 1,386 records, excludes 99 undefined inputs and leaves 1,287 eligible vectors in 83 of 86 cases. Only the two pilot cases ran. No speed or promotion credit.

## Reproduce

Use [DARPA TRACTOR revision 37960ee](https://github.com/DARPA-TRACTOR-Program/PUBLIC-Test-Corpus/tree/37960ee08a7c644ee66e29855eca33903f702e67). Place its `Public-Tests` tree in `out/tractor/37960ee08a7c644ee66e29855eca33903f702e67/`. The pilot checks source SHA-256s and all 180 input Git blob IDs before compilation. Preserve MIT Lincoln Laboratory and Zstandard notices. The inventory and scorer came from Foundry Cycle 1.8. The nested development checkout supplies the desktop RAM recipe, C2Rust 0.22.1 and the previously built kernel-foundry CLI. From the outer root run

```bash
set -eu
p=$PWD/foundry-lab/research/tractor
python3 -B "$p/test_score.py"
python3 -B "$p/ktap.py"
cd kernel-foundry
tools/ram python3 -B "$p/pilot.py"
tools/ram python3 -B "$p/sqrt_checks.py"
```

Each pilot creates a fresh private output directory under `out/tractor` and runs `score.py pilot` on each normalized file. Repeat from foundry-lab with `python3 -B research/tractor/score.py pilot ../out/tractor/RUN/direct.jsonl`. Keep `commands.log` including warnings. The first run was `pilot-rn36k4h8`. After correcting the Rust malloc declaration the second was `pilot-ose5pgqn`. Both matched. The latter additionally rejected a wrong verdict and a missing record, matched 64 held-out VM traces and 32 buffers, and located 32 injected writes at byte 1 despite unchanged return offsets. Held-out SHA-256 `b61f10645602b86d2e9b287f9b051e2d16b277ea3500a1f04295047936cd2814`.

## Interpretation

All routes use the corpus C CLI and VM utility ABI, one fresh VM per arm, `gcc -O2 -fwrapv` and equivalent optimized Rust with wrapping arithmetic. The direct core implements the program and line offsets in Rust with narrow C ABI boundaries. These are informed implementations. The comparison was not blind. The line harness supplies a trailing NUL and pads short inputs to the declared size, including test07. It observes output strings, ordered offsets and input stability. It is a local harness, separate from the full public container runner.

The staged path runs C2Rust on five units and checks draft hashes. Foundry rejected `%` in the original classifier. The adapter retains signed remainder, and `kernel-foundry convert` reconstructs the scalar bucket and next-position operations via C2Rust. The remaining code includes raw C2Rust pointer and global operations. The staged rustc build emitted 174 warnings. Keep this route experimental. The direct route and the staged route share the C driver and expected outputs. No kernel safety claim follows.

## Independent checks

The bounded native replay uses the cached Linux 7.3.8 preprocessed C function with a portable highest-bit implementation, the repository Rust implementation and Python integer square root. All 65,555 observations matched. The compiled mutant returned 65 instead of 64 at 4096. The WebAssembly C port first failed at 4294967296 due to 32-bit unsigned long literals. Explicit 64-bit literals matched the same observations in Node. This is bounded testing, without a symbolic proof or independent Wasm-derived Rust translation.

`python3 -B research/tractor/linked.py RUN_DIRECTORY` checks the selected build against its two recorded Kbuild passes, configuration, Rust source, archive member inventory, object and first final ELF using the repository audit. The old `034e36f0` config has no Rust. The selected `b91cf097` config enables Rust. All 63 bytes at `0xffffffff8144ba16` matched after the PLT32 return thunk at offset 59. Build ID `193bc3e8f94d4c73ac2d858943d72606ca52d016`. A changed instruction and an identical object attributed to the wrong unit were rejected. The archive membership receipt is retained. The original thin archive and link map were unavailable for separate extraction.

The pinned tree already has `lib/math/tests/int_sqrt_kunit.c` with the `math-int_sqrt` suite. The selected configuration disables KUnit. `ktap.py` only checks an isolated expected document. One complete and six invalid synthetic records were exercised. A separately authorized diagnostic build and actual in-kernel run remain open. Keep the Euler checks intact. Promotion remains on HOLD and no bare metal test may precede 168 hours of VM endurance.
