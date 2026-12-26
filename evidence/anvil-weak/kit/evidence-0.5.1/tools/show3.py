import sqlite3, json
db = sqlite3.connect('file:/home/claude/anvil-051/out-fix2/state/anvil.sqlite?mode=ro', uri=True)
for k, s, r, d in db.execute("select key,state,reason,data from items where key like '%::mach_get_cmos_time' or key like '%::link_va_augment' or key like '%::apic_is_clustered_box'"):
    d = json.loads(d); x = d.get('result') or {}
    print(f"  {s:18} {k.split('::')[1]:<24} {r[:58]:<58} counted {x.get('tune')}+{x.get('held')} taken back {x.get('unstable')} rejected {x.get('killed')}/{x.get('mutants')}")
print(' ', dict(db.execute('select state,count(*) from items group by state')))
