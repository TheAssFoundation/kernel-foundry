"""What a pass of the in-kernel judge (walk.py) may be called: the Rust and the C agree ON THE PATHS THAT RAN, and
nothing is said about a branch that never ran. The owner's handoff of 31 December 2026, point 5: "'Pointers agree'
counts only for the paths that ran. Say it that way, and list the branches that didn't."
    python3 evidence/anvil-vm/paths.py WALK.json [OUT.txt]
Per function: the statement, then every branch direction that did not run (where, the instruction, which way).
Written with AI assistance (Claude)."""
import json, sys


def say(r, tag='rust'):
    """One function's statement, for the translation in file `tag`."""
    f = (r.get('files') or {}).get(tag)
    if r.get('outcome') != 'ok' or not f:
        return f"{r['name']}: not judged ({r.get('outcome')})"
    b, n = r.get('branches', 0), r.get('branches_run', 0)
    paths = 'it has no branch of its own' if not b else f'{n} of {b} branch directions ran' + ('' if n < b else ': every one')
    if f['told']:
        return f"{r['name']}: DIFFERS from the C on {f['told']} of {f['states']} states ({paths})"
    return (f"{r['name']}: agrees with the C on the paths that ran: {f['states']} states from {r.get('real_calls')} real call(s), {paths}"
            + (f"; {b - n} NOT RUN, nothing is known about them" if n < b else ''))


def not_run(r):
    return [f"    not run: {u['at']}  {u['text']}  never {u['never']}" for u in r.get('unknown') or []]


def text(rows, tag='rust'):
    L, ran, of, full = [], 0, 0, 0
    for r in rows:
        L.append(say(r, tag)); L += not_run(r)
        if r.get('outcome') == 'ok':
            ran += r.get('branches_run', 0); of += r.get('branches', 0); full += r.get('branches', 0) == r.get('branches_run', 0)
    ok = [r for r in rows if r.get('outcome') == 'ok']
    head = (f"{len(ok)} functions judged in the booted kernel. A pass says: the same return value, calls and writes as the C ON THE PATHS THAT RAN.\n"
            f"{ran} of {of} branch directions ran; {of - ran} did not, and for those nothing is known. Every branch ran in {full} of {len(ok)} functions.\n"
            "A pass here stays WEAK (the owner, 30 December 2026). One call at a time: races between processors are not seen at all.\n")
    return head + '\n' + '\n'.join(L) + '\n'


if __name__ == '__main__':
    t = text(json.load(open(sys.argv[1])))
    if len(sys.argv) > 2:
        open(sys.argv[2], 'w').write(t)
    print(t if len(sys.argv) < 3 else t.split('\n\n')[0])
