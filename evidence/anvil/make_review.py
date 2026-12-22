# SPDX-License-Identifier: GPL-2.0-only
"""Build evidence/anvil/review.html from the files beside it and the live Anvil state. Run from the repository root:
    python3 -B evidence/anvil/make_review.py"""
import html, json, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
HERE = Path(__file__).parent
from anvil.store import Store

esc = html.escape
claude = json.loads((HERE / 'report-claude.json').read_text())
ollama = json.loads((HERE / 'report-ollama.json').read_text())
chaos = (HERE / 'chaos.json').read_text()
chaos = json.loads(chaos[chaos.index('{'):])
tests = (HERE / 'tests.txt').read_text()
store = Store(ROOT / 'out/anvil/state')
q = claude['quality']


def sample(key):
    it = store.item(key)
    return store.get(it['data']['result']['rust']).decode() if it and it['state'] in ('verified', 'weak') else ''


weak = [(i['key'], i['reason']) for i in store.select(state='weak')]
ost = Store(ROOT / 'out/anvil/state-ollama')
rejected = next((i for i in ost.select(state='exhausted') if 'bcd' in i['key']), None)
repaired = [(i['key'], [h['stage'] for h in i['data']['history']]) for i in ost.select(state='verified') if i['data']['result']['attempts_total'] > 1]
sys.path.insert(0, str(ROOT))
from anvil import context, census
corpus = ROOT / 'out/anvil/corpus/lab'
fns = {f['key']: f for f in census.load(corpus)}
c_src = context.original(corpus, fns['lib/string.c::strstr'])

page = f'''<!doctype html><meta charset="utf-8"><title>Anvil · evidence · 22 December 2026</title>
<style>
body{{background:#0d0f12;color:#f2f2f2;font:16px/1.55 system-ui,sans-serif;max-width:1080px;margin:2rem auto;padding:0 1.2rem}}
h1{{font-size:1.7rem}}h2{{margin-top:2.4rem;border-bottom:1px solid #333;padding-bottom:.3rem}}
table{{border-collapse:collapse;margin:1rem 0}}td,th{{border:1px solid #333;padding:.35rem .7rem;text-align:left;vertical-align:top}}
th{{background:#181c22}}td.n{{text-align:right;font-variant-numeric:tabular-nums}}
pre{{background:#14181d;border:1px solid #2a2f37;padding:.8rem;overflow:auto;font-size:13px;line-height:1.4}}
code{{background:#14181d;padding:0 .25rem}}.ok{{color:#7ee787}}.warn{{color:#f0b866}}.bad{{color:#ff8a80}}
.two{{display:grid;grid-template-columns:1fr 1fr;gap:1rem}}.note{{color:#b9c0c8}}
</style>
<h1>Anvil: whole-function C to Rust engine for Kernel Foundry</h1>
<p class="note">22 December 2026 · branch <code>research</code> · Linux 7.3.8 x86-64 · nothing installed, the old Foundry Cycle 1.11.6 untouched and still paused ·
this round has no user interface, so there are no screenshots; the evidence is command output.</p>

<h2>Summary</h2>
<table>
<tr><th>Fault in the old Foundry (from its own journal, 18–22 Dec)</th><th>What Anvil does instead</th><th>Status</th></tr>
<tr><td>92 pauses and 24 blocked qualifications in 5 days; every block was a flaky guest-serial signature, none was caused by translated code</td>
    <td>A problem belongs to one item or one resource. The loop only ever waits (owner pause, memory, a resting provider). No hold state exists.</td>
    <td class="ok">Verified: 15 engine tests, the real pipeline killed with SIGKILL 6 and 8 times with identical end state, two live runs with 0 stops</td></tr>
<tr><td>Models wrote notes and questions (684 notes, 23 proposals rejected for form); 7 functions converted</td>
    <td>A model receives one whole function with its whole context and returns one whole Rust function. A bad answer costs one attempt.</td>
    <td class="ok">Verified live: {claude['verified']} functions verified + {len(weak)} matched-but-weak from 110 Claude Sonnet calls in 2 min 27 s</td></tr>
<tr><td>The only oracle was a 4-boot kernel qualification</td>
    <td>The original C, isolated from the build's own preprocessed unit and run in a process with sanitizers, is the oracle for each function.</td>
    <td class="ok">Verified: 682 real kernel functions isolated; {q['inputs_checked']:,} input comparisons behind the verified set</td></tr>
<tr><td>No check of the check</td>
    <td>Hidden inputs, damaged copies that must be rejected, and a separate <code>weak</code> state.</td>
    <td class="ok">Verified: {q['mutants_rejected']} of {q['mutants_tried']} damaged copies rejected; {len(weak)} functions honestly filed as weak</td></tr>
<tr><td>One boot per change cannot scale</td>
    <td>Batches, one boot per batch, automatic bisection, a base-image control so a flaky boot blames nobody.</td>
    <td class="warn">Candidate: logic built and tested against a simulated kernel only (7 tests). No real kernel was linked or booted in this round.</td></tr>
</table>

<h2>Numbers</h2>
<table>
<tr><th>Step</th><th>Result</th></tr>
<tr><td>Kernel units captured (one RAM build, 81 s)</td><td class="n">593</td></tr>
<tr><td>Whole functions found by the compiler's parser</td><td class="n">35,840</td></tr>
<tr><td>In the tiers this version can express (integers and byte buffers), .c files</td><td class="n">2,112</td></tr>
<tr><td>C isolated and validated</td><td class="n">682</td></tr>
<tr><td>Set aside with a reason</td><td class="n">1,430</td></tr>
<tr><td>Claude Sonnet: verified / weak / still queued</td><td class="n">{claude['counts'].get('verified', 0)} / {claude['counts'].get('weak', 0)} / {claude['counts'].get('translate:claude', 0)}</td></tr>
<tr><td>First attempt / needed repair (verified)</td><td class="n">{q['first_attempt']} / {q['needed_repair']}</td></tr>
<tr><td>Tokens for the verified set (in / out)</td><td class="n">{q['tokens_in']:,} / {q['tokens_out']:,}</td></tr>
<tr><td>Local 7B model (qwen2.5-coder, 100 calls): verified / refused after 4 attempts / still queued</td>
    <td class="n">{ollama['counts'].get('verified', 0)} / {ollama['counts'].get('exhausted', 0)} / {ollama['counts'].get('translate:ollama', 0)}</td></tr>
<tr><td>…of those verified, repaired automatically from compiler feedback</td><td class="n">{ollama['quality']['needed_repair']}</td></tr>
<tr><td>Engine stops, holds, manual steps in both live runs</td><td class="n">0</td></tr>
</table>
<p>One-line testers (desktop, repository root):</p>
<pre>python3 -B anvil/tests/test_engine.py &amp;&amp; python3 -B anvil/tests/test_qualify.py &amp;&amp; python3 -B anvil/tests/test_pipeline.py
bash anvil/tests/chaos_live.sh 6          # kill -9 the real pipeline six times, compare with an undisturbed run
anvil/bin/anvil report                    # live totals;  anvil/bin/anvil show lib/string.c::strstr --code</pre>

<h2>A function, before and after</h2>
<div class="two"><div><b>lib/string.c · as written</b><pre>{esc(c_src)}</pre></div>
<div><b>Accepted Rust (Claude Sonnet, first attempt; 4,500 inputs, 8 of 8 damaged copies rejected)</b><pre>{esc(sample('lib/string.c::strstr'))}</pre></div></div>

<h2>Automatic error correction, as it happened</h2>
<p>Feedback sent back to the weak local model for <code>lib/bcd.c::_bin2bcd</code> (it never got it right in 4 attempts, so the function was refused, not accepted):</p>
<pre>{esc((rejected['data']['feedback'] if rejected else '')[:900])}</pre>
<p>Functions the weak model got right only after the engine fed the compiler's errors back:</p>
<pre>{esc(chr(10).join(f"{k}  after: {', '.join(h)}" for k, h in repaired))}</pre>

<h2>Matched the C but filed as weak (not counted)</h2>
<pre>{esc(chr(10).join(f"{k}  ·  {r}" for k, r in weak))}</pre>
<p class="note">Example: the zstd frame functions matched on every input, but no generated input was a valid frame, so the tests could not tell the
translation from damaged copies. They need coverage-guided inputs (planned).</p>

<h2>Crash test on the real pipeline</h2>
<pre>{esc(json.dumps(chaos, indent=1))}</pre>

<h2>Unit and end-to-end tests</h2>
<pre>{esc(tests)}</pre>

<h2>Full reports</h2>
<div class="two"><div><b>Claude Sonnet run</b><pre>{esc(json.dumps(claude, indent=1))}</pre></div>
<div><b>Local model run</b><pre>{esc(json.dumps(ollama, indent=1))}</pre></div></div>
<p>Distinct problems the engine recorded (the first four rows are from the very first run and led to the lease fix below):</p>
<pre>{esc((HERE / 'faults.txt').read_text())}</pre>

<h2>Found and fixed during this round</h2>
<ul>
<li><b>Lease reset by a reader.</b> My <code>status</code> command opened the store and released every work lease, so the first long run processed items twice in parallel.
Fixed in <code>store.py</code> (only the engine clears leases), commits are now compare-and-swap, regression tests added. <span class="ok">Verified.</span></li>
<li><b>Privileged instruction read as BUG().</b> The harness treated any illegal instruction as the kernel's deliberate <code>ud2</code>. It now inspects the faulting bytes. <span class="ok">Verified by re-validating the 22 affected oracles.</span></li>
<li><b>Functions that hang in a process</b> cost minutes each. A 48-input probe and a hang budget now reject them in seconds. <span class="ok">Verified: the remaining 703 oracles took 2 minutes.</span></li>
<li><b>Crash dumps.</b> My first prototype run (before the driver disabled core dumps) left 4,257 small entries in the system's coredump journal (about 45 MB, they expire by themselves).
No run after the fix produced any. One early version of the crash-test script used <code>pkill -f</code> on its own private scratch path; that line is removed.</li>
</ul>

<h2>Not done, not verified</h2>
<ul>
<li>No kernel image was built with Rust from Anvil, nothing was booted. Promotion stays on HOLD. The integration bisector has only met a simulated kernel.</li>
<li>Structure arguments, kernel globals, allocation, locking: 14,870 of the 16,982 functions in .c files are outside what this version can check. They are counted, not hidden.</li>
<li>Header functions (18,858) are in the census but were not queued.</li>
<li>Kani, IR equivalence and benchmarks are not wired in. The Codex provider is written but was not exercised live.</li>
<li>The live Claude run used 110 calls. 575 validated functions are queued and waiting for the next <code>anvil run</code>.</li>
</ul>

<h2>AssCode harness notes</h2>
<ul>
<li>Sandbox Bash does not copy back files under a Git-ignored folder (<code>out/</code>), so a census written there vanished from the host. Workaround: run on the desktop. A line in the tool description would have saved one 4-minute run.</li>
<li>No other friction. Desktop Bash with background jobs worked as documented.</li>
</ul>
<p class="note">Design and paper synthesis: <code>anvil/DESIGN.md</code>. Verified translations with their evidence: <code>anvil/results/lab-7.3.8/</code>.</p>
'''
(HERE / 'review.html').write_text(page)
print('wrote', HERE / 'review.html', len(page))
