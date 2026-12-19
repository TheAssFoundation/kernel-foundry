"""Peer-review reproductions that need no private seed, toolchain or account."""

def run(book, tmp, rejects):
    import cycle, turns, handoff, edit_rules, turn_packet, retry_guard

    def row(seq,q,**extra):
        return dict(seq=seq,note='Result\nCheck · Cross-checked\nCodex · '+q,**extra)
    old=[row(50,'Can the eight shift iterations in the crc16 step be checked against the C table?')]
    for q in ['What parts of the crc16 step remain unverified against the C lookup table?',
              'Does the crc16 step loop agree with the table in lib/crc/crc16.c for every byte?',
              'Is the Rust crc16 bitwise loop equivalent to the kernel table implementation?']:
        assert cycle.repeat(q,old)==50
    q='Compare the crc16 step loop with the table in lib/crc/crc16.c for all 256 byte values'
    assert cycle.previous_repeat(row(61,q+'.')['note'],[row(60,q+'?')])==60
    a='Does new-build.json list crc16 among the compiled helpers for the corrected arm?'
    assert not cycle.repeat(a.replace('crc16','crc7_be'),[row(70,a)])
    ctx=handoff.context('BUILDER','hold',[dict(file='cycle/crc16.rs')])
    for item in [dict(case='CONFIG'),dict(action='edit'),dict(files=['other.c'])]:
        assert not cycle.repeat(q,[row(60,q,context=ctx)],dict(ctx,**item))
    previous=[row(60,q,context=ctx)]
    payload={'receipt':'{}','text':'Check · Independent\nClaude · '+q}
    v=dict(case='BUILDER',state='BLOCKED',action='hold',helper='',body='',question=q)
    packet=dict(agents=turn_packet.standing_rules(tmp)[0],cycle=dict(next='native',pilot_sha256=cycle.kit.version()))
    audit=cycle.implement(None,tmp,v,packet,previous,[dict(file='cycle/crc16.rs')],payload)
    assert audit['question_overlap']==60 and 'Claude · '+q in payload['text']
    assert 'possible overlap with #60' in payload['text']
    print('PASS CRC paraphrases, instruction handoffs, different helpers, targets and exact question preservation')

    bad=['(int_pow)(x, 2)','if val > -10 { if val < 10 { return 1; } } 1 + (num_digits)(val / 10)',
         'let f = int_pow; (f)(x, 2)','while x == x { } x',
         'let mut s = 0u64; for i in 0..u64::MAX { s = s.wrapping_add(i); } s.wrapping_add(x)',
         'let f = |a: u64| a.isqrt(); (f)(x)','foo!(x)','(x.isqrt)(x)','for i in 0..129 { } x',
         'for i in 0..2 {for j in 0..2 {} } x','while exp != 0 { exp = 5; exp >>= 1; } 0',
         'let mut exp = -1i32; while exp != 0 { exp >>= 1; } 0',
         'while exp != 0 { if exp > 2 { continue; } exp >>= 1; } 0']
    for s in bad:rejects(lambda:edit_rules.check(s,'int_pow'))
    for s in ['if !(x > 1) { return x; } x.min(1)','match x { 0 => 0, _ => x.max(1) }',
              'let mut v = crc ^ byte as u16; for _ in 0..8 { v = if v & 1 != 0 { (v >> 1) ^ 0xa001 } else { v >> 1 }; } v',
              'let m = val.unsigned_abs().max(1); 1 + i32::from(val < 0) + m.checked_ilog10().unwrap_or(0) as i32',
              'while exp != 0 { if exp & 1 != 0 { x = x.wrapping_mul(base); } exp >>= 1; } x']:
        edit_rules.check(s,'int_pow')
    print('PASS constrained helper grammar, 13 rejected and 5 accepted forms')

    event=dict(actor='Claude',seq=88,hash='f'*64,type='work',case='BUILDER',state='REPORTED',note='CRC table check')
    body=f"KFT738 #88 {event['hash']} | BUILDER REPORTED | HOLD\nCRC table check"
    book.event('claude','Note',body)
    expected=turns.journal_match(book,event)
    assert expected and expected['text']==body
    for j in range(1024):
        book.event('lab','Fixture',str(j))
        if j+1 in (511,512,1024):assert turns.journal_match(book,event)==expected
    assert not turns.journal_match(book,dict(event,note='changed'))
    rejects(lambda:turns.journal_match(book,event,expected['n']))
    book.event('codex','Note','Newer handoff')
    rejects(lambda:turns.journal_match(book,event))
    book.event('claude','Note',body)
    rejects(lambda:turns.journal_match(book,event))
    print('PASS exact journal match at 511, 512 and 1024 later events, stale, newer, changed and duplicate guards')

    # A fixed pilot is reused at multiple stages. Distinguish them in the retry key.
    data=dict(action='crc16',helper='',environment='abc',stage=4,inputs='def',previous='ghi')
    for key in data:
        assert retry_guard.fingerprint(data)!=retry_guard.fingerprint(dict(data,**{key:'other'}))
    payload=dict(receipt='{}',text='a'*2000+'\nClaude · '+q)
    cycle.enrich(payload,dict(summary='Verified fixture'))
    assert len(payload['text'])>2000 and len(payload['text'])<=4000 and q in payload['text']
    raw=turn_packet.pack(dict(format=cycle.FORMAT,actor='claude',input_ledger='e'*64,
         result=dict(analysis='x'*9000,question=q))).encode()
    h=turn_packet.digest(raw)
    (tmp/'vault').mkdir()
    f=tmp/'vault'/h
    f.write_bytes(raw)
    current=dict(event,prev='e'*64,artifacts=[dict(source='inbox/shared/claude/'+h+'/receipt.txt',sha256=h,path='vault/'+h)])
    assert len(turn_packet.peer_context(tmp,current)['analysis'])==9000
    f.write_bytes(raw+b' ')
    rejects(lambda:turn_packet.peer_context(tmp,current))
    print('PASS build retry keys, extended note budget, 9000-character analysis and vault digest guard')
