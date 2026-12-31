# SPDX-License-Identifier: GPL-2.0-only
from push import *
def dead(exe, sites):
    """Places no instruction leads to: the one before always jumps away or returns, and nothing jumps in."""
    d = [l for l in run(['llvm-objdump', '-d', '--no-show-raw-insn', exe], timeout=60).out.splitlines() if re.match(r'\s*[0-9a-f]+:\s', l)]
    at = [int(re.match(r'\s*([0-9a-f]+):', l)[1], 16) for l in d]
    into = {int(m[1], 16) for l in d for m in [re.search(r'\bj\w+\s+0x([0-9a-f]+)', l)] if m}
    out = set()
    for a in sites:                       # a = the address after the guard call; the block starts at the mov before it
        i = at.index(a) - 2
        while at[i] not in into and not re.search(r':\s+(jmp|retq|int3)', d[i - 1]) and not re.match(r'.*(push|sub).*rsp', d[i]) and i > 0 and not re.search(r':\s+j', d[i - 1]): i -= 1
        if at[i] not in into and re.search(r':\s+(jmp|retq)', d[i - 1]): out.add(a)
    return out
if __name__ == '__main__':
    S = Lines(EXE); all_ = static_sites(EXE); x = dead(EXE, all_)
    for a in sorted(x): print(hex(a), ' < '.join('%s:%d' % (f[0], f[2]) for f in S(a, True)[:3]))
