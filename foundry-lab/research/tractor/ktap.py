"""Fail closed on an isolated KTAP document for the single math-int_sqrt suite."""
import re,sys
from pathlib import Path

def require(ok):
    if not ok:raise ValueError('Incomplete, failed or unexpected KTAP')

def verify(data,count):
    lines=[s.strip() for s in data.splitlines() if s.strip()]
    def one(pattern):
        require(lines and re.fullmatch(pattern,lines.pop(0)))
    def header(name=None,n=1):
        one('KTAP version 1')
        if name:one('# Subtest: '+name)
        one(r'1\.\.'+str(n))
    require(count>0);header();header('math-int_sqrt');header('int_sqrt_test',count)
    for i in range(1,count+1):one(f'ok {i} (?:- )?[^#]+')
    for name in ['int_sqrt_test','math-int_sqrt']:
        while lines and lines[0].startswith('#'):
            require(re.fullmatch(r'# (?:[\w-]+: |Totals: )pass:[1-9]\d* fail:0 skip:0 total:[1-9]\d*',lines.pop(0)))
        one('ok 1 (?:- )?'+name)
    require(not lines)

if __name__=='__main__':
    if len(sys.argv)==3:
        verify(Path(sys.argv[1]).read_text(),int(sys.argv[2]));print('KTAP structure and required results match')
    elif len(sys.argv)==1:
        head='KTAP version 1\n';fixture=head+'1..1\n'+head+'# Subtest: math-int_sqrt\n1..1\n'+head+'# Subtest: int_sqrt_test\n1..2\nok 1 a\nok 2 b\nok 1 int_sqrt_test\nok 1 math-int_sqrt\n'
        verify(fixture,2)
        for edit in ['', 'ok 2 b # SKIP', 'not ok 2 b', 'ok 1 b']:
            try:verify(fixture.replace('ok 2 b',edit),2)
            except ValueError:continue
            raise AssertionError(edit)
        for line in ['1..2','ok 1 math-int_sqrt']:
            try:verify(fixture.replace(line,''),2)
            except ValueError:continue
            raise AssertionError(line)
        print('Synthetic KTAP only. Accepted complete and rejected six invalid documents.')
    else:raise SystemExit('Usage: ktap.py [FILE EXPECTED_CASE_COUNT]')
