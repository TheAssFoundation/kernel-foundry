# SPDX-License-Identifier: GPL-2.0-only
"""For Anvil's tier `+walked` (anvil/walked.py): the walk's report as a contract and inputs, written to walked.json.
Run after push.py, with the contract Anvil made itself in cands.json. Written with AI assistance (Claude)."""
from feed import *
if __name__ == '__main__':
    c, tune, held, grow, g = setup()
    json.dump(dict(contract=c, tune=[v.hex() for v in tune], held=[v.hex() for v in held], walk=json.load(open(W / 'walk.json')),
                   values=sum(len(v) for v in g.pick.values())), open(W / 'walked.json', 'w'))
