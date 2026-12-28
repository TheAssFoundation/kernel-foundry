# SPDX-License-Identifier: GPL-2.0-only
"""Durable state. One SQLite file holds every work item and a small number of
meaningful events; a content-addressed folder holds the artifacts worth
keeping. Every transition is one transaction, so the process can be killed at
any instant and the next start continues from the last committed step."""
import hashlib, json, os, sqlite3, threading, time
from pathlib import Path
from compression import zstd

SCHEMA = '''
PRAGMA journal_mode=WAL;
PRAGMA synchronous=NORMAL;
CREATE TABLE IF NOT EXISTS items(
  key TEXT PRIMARY KEY,
  state TEXT NOT NULL,
  priority INTEGER NOT NULL DEFAULT 0,
  not_before REAL NOT NULL DEFAULT 0,
  lease_until REAL NOT NULL DEFAULT 0,
  tries INTEGER NOT NULL DEFAULT 0,      -- transient retries in the current state
  reason TEXT NOT NULL DEFAULT '',
  data TEXT NOT NULL DEFAULT '{}',
  created REAL NOT NULL,
  updated REAL NOT NULL);
CREATE INDEX IF NOT EXISTS runnable ON items(state, not_before, priority);
CREATE TABLE IF NOT EXISTS faults(
  stage TEXT, cls TEXT, sig TEXT, n INTEGER, first REAL, last REAL, sample TEXT,
  PRIMARY KEY(stage, cls, sig));
CREATE TABLE IF NOT EXISTS events(n INTEGER PRIMARY KEY, at REAL, key TEXT, kind TEXT, detail TEXT);
CREATE TABLE IF NOT EXISTS kv(k TEXT PRIMARY KEY, v TEXT);
'''


RECHECK = 2_000_000      # how far below new work a recheck stands (lengths are capped at 1,000,000)


class Store:
    def __init__(self, root):
        self.root = Path(root)
        (self.root / 'cas').mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()
        self.db = sqlite3.connect(self.root / 'anvil.sqlite', check_same_thread=False, timeout=60)
        self.db.executescript(SCHEMA)

    def clear_leases(self):
        """Only the engine calls this, at start, while it holds the engine lock: a lease left in the file then
        means "a worker of a dead engine had this". Read-only tools must never do it."""
        with self.lock, self.db:
            self.db.execute('UPDATE items SET lease_until=0')

    # ---- artifacts -------------------------------------------------------
    def put(self, data):
        if isinstance(data, str):
            data = data.encode()
        h = hashlib.sha256(data).hexdigest()
        p = self.root / 'cas' / h[:2] / (h + '.zst')
        # An empty file is what a power cut leaves of a blob that was being written (27 Dec 2026: ten of them, four in use).
        # It counts as missing, and a new blob is on the drive before it gets its name.
        if not p.exists() or p.stat().st_size == 0:
            p.parent.mkdir(exist_ok=True)
            tmp = p.with_name(f'.{h}.{os.getpid()}.{threading.get_ident()}')
            with open(tmp, 'wb') as f:
                f.write(zstd.compress(data, level=6))
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp, p)
        return h

    def get(self, h):
        return zstd.decompress((self.root / 'cas' / h[:2] / (h + '.zst')).read_bytes())

    def put_json(self, obj):
        return self.put(json.dumps(obj, sort_keys=True, separators=(',', ':')))

    def get_json(self, h):
        return json.loads(self.get(h))

    # ---- items -----------------------------------------------------------
    def add(self, key, state, priority=0, data=None, now=None):
        now = time.time() if now is None else now
        with self.lock, self.db:
            cur = self.db.execute('INSERT OR IGNORE INTO items(key,state,priority,data,created,updated) VALUES(?,?,?,?,?,?)',
                                  (key, state, priority, json.dumps(data or {}, sort_keys=True), now, now))
            return cur.rowcount == 1

    def item(self, key):
        with self.lock:
            r = self.db.execute('SELECT key,state,priority,not_before,lease_until,tries,reason,data FROM items WHERE key=?', (key,)).fetchone()
        return self._row(r) if r else None

    @staticmethod
    def _row(r):
        return dict(key=r[0], state=r[1], priority=r[2], not_before=r[3], lease_until=r[4], tries=r[5], reason=r[6], data=json.loads(r[7]))

    def lease(self, states, now, seconds, limit, skip_states=()):
        """Atomically hand out up to `limit` runnable items."""
        states = [s for s in states if s not in skip_states]
        if not states or limit <= 0:
            return []
        marks = ','.join('?' * len(states))
        with self.lock, self.db:
            rows = self.db.execute(
                f'SELECT key,state,priority,not_before,lease_until,tries,reason,data FROM items '
                f'WHERE state IN ({marks}) AND not_before<=? AND lease_until<=? ORDER BY priority DESC, updated LIMIT ?',
                (*states, now, now, limit)).fetchall()
            for r in rows:
                self.db.execute('UPDATE items SET lease_until=? WHERE key=?', (now + seconds, r[0]))
        return [self._row(r) for r in rows]

    def move(self, key, state, data=None, reason='', not_before=0, tries=0, now=None, event=None, expect=None):
        """The only way an item changes. Releases the lease. With `expect`, the move happens only if the item is
        still in that state: a step that ran twice (crash, restart, stale lease) commits once."""
        now = time.time() if now is None else now
        with self.lock, self.db:
            if expect is not None:
                r = self.db.execute('SELECT state FROM items WHERE key=?', (key,)).fetchone()
                if not r or r[0] != expect:
                    return False
            if data is None:
                self.db.execute('UPDATE items SET state=?,reason=?,not_before=?,tries=?,lease_until=0,updated=? WHERE key=?',
                                (state, reason, not_before, tries, now, key))
            else:
                self.db.execute('UPDATE items SET state=?,reason=?,not_before=?,tries=?,lease_until=0,updated=?,data=? WHERE key=?',
                                (state, reason, not_before, tries, now, json.dumps(data, sort_keys=True), key))
            if event:
                self.db.execute('INSERT INTO events(at,key,kind,detail) VALUES(?,?,?,?)', (now, key, event, reason[:500]))
        return True

    def prio(self, key, value):
        """Higher goes first within a stage. An item's own number is minus its length (small functions first, cmd_add);
        judging a stored result again is RECHECK below that, so a new answer never waits behind it."""
        with self.lock, self.db:
            self.db.execute('UPDATE items SET priority=? WHERE key=?', (value, key))

    def release(self, key, not_before=0, tries=None, now=None, expect=None):
        now = time.time() if now is None else now
        with self.lock, self.db:
            if expect is not None:
                r = self.db.execute('SELECT state FROM items WHERE key=?', (key,)).fetchone()
                if not r or r[0] != expect:
                    return
            if tries is None:
                self.db.execute('UPDATE items SET lease_until=0,not_before=?,updated=? WHERE key=?', (not_before, now, key))
            else:
                self.db.execute('UPDATE items SET lease_until=0,not_before=?,tries=?,updated=? WHERE key=?', (not_before, tries, now, key))

    def counts(self):
        with self.lock:
            return dict(self.db.execute('SELECT state,count(*) FROM items GROUP BY state').fetchall())

    def select(self, state=None, like=None, limit=100000):
        q, args = 'SELECT key,state,priority,not_before,lease_until,tries,reason,data FROM items', []
        cond = []
        if state:
            cond.append('state=?'); args.append(state)
        if like:
            cond.append('key LIKE ?'); args.append(like)
        if cond:
            q += ' WHERE ' + ' AND '.join(cond)
        with self.lock:
            return [self._row(r) for r in self.db.execute(q + ' ORDER BY key LIMIT ?', (*args, limit)).fetchall()]

    def next_wakeup(self, states, now):
        if not states:
            return None
        marks = ','.join('?' * len(states))
        with self.lock:
            r = self.db.execute(f'SELECT min(max(not_before,lease_until)) FROM items WHERE state IN ({marks})', tuple(states)).fetchone()
        return r[0]

    # ---- fault ledger (aggregated: one row per distinct problem) ------------
    def fault(self, stage, cls, sig, sample, now=None):
        now = time.time() if now is None else now
        with self.lock, self.db:
            self.db.execute('INSERT INTO faults VALUES(?,?,?,1,?,?,?) ON CONFLICT(stage,cls,sig) DO UPDATE SET n=n+1,last=excluded.last',
                            (stage, cls, sig, now, now, sample[:2000]))

    def faults(self):
        with self.lock:
            return [dict(stage=a, cls=b, sig=c, n=d, first=e, last=f, sample=g)
                    for a, b, c, d, e, f, g in self.db.execute('SELECT * FROM faults ORDER BY n DESC')]

    def event(self, key, kind, detail='', now=None):
        with self.lock, self.db:
            self.db.execute('INSERT INTO events(at,key,kind,detail) VALUES(?,?,?,?)', (time.time() if now is None else now, key, kind, detail[:500]))

    def events(self, limit=50):
        with self.lock:
            return self.db.execute('SELECT at,key,kind,detail FROM events ORDER BY n DESC LIMIT ?', (limit,)).fetchall()

    def kv(self, k, v=None):
        with self.lock, self.db:
            if v is None:
                r = self.db.execute('SELECT v FROM kv WHERE k=?', (k,)).fetchone()
                return json.loads(r[0]) if r else None
            self.db.execute('INSERT OR REPLACE INTO kv VALUES(?,?)', (k, json.dumps(v)))
