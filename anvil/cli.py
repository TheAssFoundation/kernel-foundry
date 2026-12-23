# SPDX-License-Identifier: GPL-2.0-only
"""Command line. Every command either reads state or adds work; none of them
can put the engine into a state that needs repair."""
import argparse, collections, json, os, sys, time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = Path(os.environ.get('ANVIL_OUT', ROOT / 'out/anvil'))


def corpus_dir(name):
    p = OUT / 'corpus' / name
    if not (p / 'tu.jsonl').exists():
        sys.exit(f'no corpus at {p}. Build one with anvil/bin/corpus {name}')
    return p


def cmd_census(a):
    from . import census
    c = corpus_dir(a.corpus)
    t = time.time()
    fns, errs, symbols = census.run_all(c, jobs=a.jobs)
    census.save(c, fns, errs, symbols)
    own = [f for f in fns if f['own']]
    print(json.dumps(dict(functions=len(fns), own=len(own), header=len(fns) - len(own), unit_errors=len(errs),
                          tiers_own=dict(sorted(collections.Counter(f['tier'] for f in own).items())),
                          tiers_header=dict(sorted(collections.Counter(f['tier'] for f in fns if not f['own']).items())),
                          seconds=round(time.time() - t)), indent=1))


def main(argv=None):
    p = argparse.ArgumentParser(prog='anvil')
    from . import VERSION
    p.add_argument('--version', action='version', version='anvil ' + VERSION)
    sub = p.add_subparsers(dest='cmd', required=True)
    s = sub.add_parser('census', help='parse every unit of a corpus into whole-function records')
    s.add_argument('corpus'); s.add_argument('--jobs', type=int, default=8); s.set_defaults(fn=cmd_census)
    from . import commands
    commands.register(sub)
    a = p.parse_args(argv)
    return a.fn(a) or 0
