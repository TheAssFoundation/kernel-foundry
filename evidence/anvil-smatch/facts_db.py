#!/usr/bin/python3
# Copyright (C) 2026 TheAssFoundation.  Written with AI assistance (Claude).
# Licensed under the GPL, version 2 or later, like the rest of Smatch.
"""The facts of `smatch --facts` as a database of their own, and questions to it.

  facts_db.py build DIR [--db FILE] [--strip PREFIX]   read every *.smatch.facts below DIR
  facts_db.py show FUNCTION                            everything known about a function, in order of the source
  facts_db.py inputs FUNCTION                          its inputs and the values it decides on
  facts_db.py returns FUNCTION [--smatch smatch_db.sqlite]
  facts_db.py gaps [FUNCTION]                          what Smatch itself never reached
  facts_db.py stats

Smatch's own smatch_db.sqlite is only ever read, never written.
"""
import argparse, collections, os, re, sqlite3, sys

COLS = 'file line col function static kind param key member steps op value range note'.split()
WHO = {-1: 'global', -2: 'local', -3: 'answer of', -9: ''}


def build(top, db_file, strip):
    tmp = db_file + '.new'
    if os.path.exists(tmp):
        os.unlink(tmp)
    db = sqlite3.connect(tmp)
    db.executescript('''
        pragma journal_mode = off; pragma synchronous = off;
        create table facts (file text, line integer, col integer, function text, static integer, kind text, param integer,
                            key text, member text, steps text, op text, value text, range text, note text,
                            unique (file, line, col, function, kind, param, key, steps, op, value, note));''')
    files = lines = bad = 0
    for d, _, names in os.walk(top):
        for n in sorted(names):
            if not n.endswith('.smatch.facts'):
                continue
            files += 1
            rows = []
            with open(os.path.join(d, n), encoding='utf8', errors='replace') as f:
                for l in f:
                    r = l.rstrip('\n').split('\t')
                    lines += 1
                    if len(r) != len(COLS):
                        bad += 1      # said below, never dropped in silence
                        continue
                    if strip and r[0].startswith(strip):
                        r[0] = r[0][len(strip):]
                    r[0] = os.path.normpath(r[0])
                    rows.append(r)
            # a header's function is read once for every file that includes it: one row is enough
            db.executemany(f"insert or ignore into facts values ({','.join('?' * len(COLS))})", rows)
    db.executescript('''
        create index facts_function on facts (function);
        create index facts_member on facts (member, kind);
        create index facts_kind on facts (kind);''')
    db.commit()
    n = db.execute('select count(*) from facts').fetchone()[0]
    db.close()
    os.replace(tmp, db_file)
    print(f'{files} files, {lines} lines, {n} different facts, {bad} lines that could not be read -> {db_file}')
    return 1 if bad else 0


def name_of(r):
    who = WHO.get(r['param'], f"parameter {r['param']}")
    return f"{who} {r['key']}".strip() + (f" {r['steps']}" if r['steps'] else '') + (f"   {r['member']}" if r['member'] else '')


def rows(db, function, where='', args=()):
    q = f'select * from facts where function = ? {where} order by file, line, col'
    return db.execute(q, (function, *args)).fetchall()


def show(db, function):
    for r in rows(db, function):
        print(f"{r['file']}:{r['line']}: {r['kind']:13} {name_of(r)}  {r['op']} {r['value']}"
              + (f"   here: {r['range']}" if r['range'] else '') + (f"   [{r['note'].strip()}]" if r['note'].strip() else ''))


def inputs(db, function):
    out = collections.OrderedDict()
    for r in rows(db, function, "and kind in ('compare','case','mask','truth','null-check','index','versus','followed','read')"):
        if r['param'] == -2 and not r['member']:
            continue
        out.setdefault((r['param'], r['key'], r['member']), []).append(r)
    for (p, k, m), rs in out.items():
        print(f"{WHO.get(p, f'parameter {p}')} {k}" + (f'   {m}' if m else ''))
        if all(r['kind'] == 'read' for r in rs):
            print(f"    read ({rs[0]['value']}), nothing in this function decides on it   {rs[0]['file']}:{rs[0]['line']}")
        for r in rs:
            if r['kind'] == 'read' or r['kind'] == 'followed' and r['note'] == 'known-not-null':
                continue
            text = {'followed': 'followed without a NULL check before it', 'truth': 'only zero or not zero', 'null-check': 'asked: is it NULL?'}.get(r['kind'], f"{r['op']} {r['value']}")
            print(f"    {(r['steps'] + ' ') if r['steps'] else ''}{text}   {r['file']}:{r['line']}   {r['note'].strip()}")


def numbers(text):
    return [x for x in re.sub(r'\[.*?\]', '', text or '').split(',') if x]


def returns(db, function, smatch):
    for r in rows(db, function, "and kind in ('return', 'return-value')"):
        print(f"{r['file']}:{r['line']}: {r['kind']:13} {r['value']}" + (f"   here: {r['range']}" if r['range'] else '') + (f"   [{r['note'].strip()}]" if r['note'].strip() else ''))
    if smatch:
        s = sqlite3.connect(f'file:{smatch}?mode=ro', uri=True)
        print('stock Smatch:', ' | '.join(x for x, in s.execute('select distinct return from return_states where function = ? and type = 0', (function,))))


def gaps(db, function):
    q, a = ("and function = ?", (function,)) if function else ('', ())
    if function:
        for r in db.execute(f"select * from facts where note like '%unseen%' {q} order by file, line", a):
            print(f"{r['file']}:{r['line']}: {r['kind']} {name_of(r)} {r['op']} {r['value']}")
        return
    for f, fn, n in db.execute("select file, function, count(*) c from facts where note like '%unseen%' group by 1, 2 order by c desc limit 60"):
        print(n, f'{f}::{fn}')


def stats(db):
    one = lambda q: db.execute(q).fetchone()[0]
    print('functions', one("select count(*) from (select distinct file, function from facts where kind = 'function')"))
    for k, n, u in db.execute("select kind, count(*), sum(note like '%unseen%') from facts group by kind order by 2 desc"):
        print(f'{n:9} {k}' + (f'   ({u} never reached by Smatch itself)' if u else ''))


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('what', choices=['build', 'show', 'inputs', 'returns', 'gaps', 'stats'])
    p.add_argument('name', nargs='?')
    p.add_argument('--db', default='smatch_facts.sqlite')
    p.add_argument('--strip', default='', help='taken off the front of every file name')
    p.add_argument('--smatch', help="Smatch's own database, to show beside")
    a = p.parse_args()
    if a.what in ('build', 'show', 'inputs', 'returns') and not a.name:
        p.error(f'{a.what} needs a name')
    if a.what == 'build':
        return build(a.name, a.db, a.strip)
    if not os.path.exists(a.db):
        p.error(f'no such database: {a.db}')
    db = sqlite3.connect(f'file:{a.db}?mode=ro', uri=True)
    db.row_factory = sqlite3.Row
    if a.what == 'returns':
        returns(db, a.name, a.smatch)
    elif a.what in ('gaps',):
        gaps(db, a.name)
    elif a.what == 'stats':
        stats(db)
    else:
        {'show': show, 'inputs': inputs}[a.what](db, a.name)
    return 0


if __name__ == '__main__':
    try:
        sys.exit(main())
    except BrokenPipeError:
        sys.exit(0)
