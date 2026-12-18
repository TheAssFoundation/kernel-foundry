# Kernel Foundry final benchmark

**Planned · No runs recorded.** Compare the three kernels on the same PC at the end of qualification. Report the numbers even if Foundry is slower. There is no minimum speedup.

## Requested test order

1. The owner's current CachyOS kernel. Record the exact installed version and configuration.
2. Standard, unmodified upstream Linux. Use the same upstream base release as Foundry where possible.
3. The Kernel Foundry Rust kernel. Record the exact build and which Rust replacements are linked.

## Suggested basic measurements

| Workload | Metric | CachyOS | Upstream | Foundry |
|---|---|---|---|---|
| Fixed CPU compression workload, one thread | MiB/s | — | — | — |
| Same CPU workload, fixed multithread count | MiB/s | — | — | — |
| Fixed source build, clean output directory | Elapsed seconds | — | — | — |
| Scheduler wake-up under the same load | Median and p99 latency in µs | — | — | — |
| Sequential reads from the same scratch file | MiB/s | — | — | — |

## Comparison notes

- Use the same hardware, userspace, tools, inputs, compiler, CPU policy, workload settings and cache preparation. Run all three in the same environment. Keep VM and bare-metal results in separate tables.
- For each workload, run one warm-up and five measured repeats. Retain every measurement, correct-output checks, errors, warnings and relevant logs. Report the median and range with units.
- Report Foundry's percentage change against each baseline. Use `100 × (Foundry / baseline − 1)` for nonzero baselines. Higher throughput is faster. Lower elapsed time and latency are faster.
- Match the upstream and Foundry configurations as closely as possible. Document unavoidable differences. Treat the CachyOS result as a comparison with the daily system. Avoid attributing differences to Rust alone when builds differ in other ways.
- Keep failed runs visible and separate from valid timings. Have Claude and Codex independently check the raw results and calculations before closing the comparison.
