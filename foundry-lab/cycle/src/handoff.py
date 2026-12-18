"""Advisory, topic-aware comparisons. Never remove or rewrite the next question."""
import re
from turn_packet import ledger_receipt
from host import STORE

# Each row is a conjunction of topic hints. Keep these narrow and test both
# collisions and paraphrases whenever adding a topic.
TOPICS={
    'sqrt-reloc-ranges': (r'int_sqrt|elf-1\.log',r'reloc|32s',r'field|offset|range|seven|4.byte|four.byte|566'),
    'string-gap-1851': (r'strtab',r'1851'),
    'crc-byte-transition': (r'\bcrc(?:16|7_be)\b',r'\b(?:table|lookup)\b',r'\b(?:loop|bitwise|iterations?|step|shift)\b'),
}
IGNORE=set('what where how should could please can about with using which this that would from your will were other these claude codex does there their give then they check independently verify confirm exact same'.split())
HELPERS=re.compile(r'\b(?:int_pow|int_sqrt|num_digits|crc16|crc7_be)\b')
FILE=re.compile(r'\b[\w.-]+\.(?:c|rs|json|log|h|sh|csv|asm)\b')
ROUTE=re.compile(r'(?im)^(?:claude|codex|next)\s*·\s*(.+)$')

def normalize(q):
    s=q.casefold()
    for concept,parts in TOPICS.items():
        if all(re.search(x,s) for x in parts):return {concept}
    return set(re.findall('[a-z0-9_]{3,}',s))-IGNORE

def questions(row):
    s=row.get('note','').strip()
    named=ROUTE.findall(s)
    if named:return [named[-1].strip()]
    if '?' in s:return [part.split('?',1)[0] for part in s.splitlines() if '?' in part]
    return [s] if s and '\n' not in s else []

def context(case,action,cites):
    return dict(case=case,action=action,files=sorted(set(c['file'] for c in cites)))

def prior(row):
    if 'context' in row:return row['context']
    doc=ledger_receipt(STORE/'KernelFoundryTesting',row)
    if doc:return context(row['case'],doc['cycle']['action'],doc['verified_excerpts'])
    return {'case':row.get('case')}

def same_target(left,right):
    for key in ('case','action'):
        if left.get(key) and right.get(key) and left[key]!=right[key]:return False
    a,b=left.get('files'),right.get('files')
    return not (a and b and set(a).isdisjoint(b))

def repeat(q,rows,ctx=None):
    left=normalize(q)
    if not left:return None
    helpers=set(HELPERS.findall(q.lower()))
    paths=set(FILE.findall(q.lower()))
    for row in reversed(rows):
        for other in questions(row):
            right=normalize(other)
            if left!=right and (len(left&right)<5 or len(left&right)/len(left|right)<0.73):continue
            targets=set(HELPERS.findall(other.lower()))
            if helpers and targets and helpers!=targets:continue
            paths2=set(FILE.findall(other.lower()))
            if paths and paths2 and paths.isdisjoint(paths2):continue
            if ctx and not same_target(ctx,prior(row)):continue
            return row['seq']
    return None

def previous_repeat(note,rows,last=None):
    ctx=prior(last) if last else None
    return next((hit for q in reversed(questions({'note':note})) if (hit:=repeat(q,rows,ctx))),None)
