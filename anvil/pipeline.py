# SPDX-License-Identifier: GPL-2.0-only
"""The life of one function.

    new ──oracle──▶ translate:<provider> ──▶ check ──▶ verified
                         ▲                    │
                         └──── feedback ◀─────┘   (whole function again, next attempt)

    attempts on a route used up  ──▶ next route (the ladder: a stronger model) ──▶ ... ──▶ exhausted
    C cannot be isolated honestly ──▶ unsupported (returns when the engine learns that tier)

`verified` means: checked alone against the original C. Linking into a kernel
image and booting it is the integration phase and has its own states."""
import hashlib, json, os, shutil, tempfile, threading
from pathlib import Path
import time
from . import census, context, oracle as oracles, pool, translate
from .engine import Engine, Stage, Step, Unsupported, Transient, Limited

# Raise when the engine can isolate or express more than before: items set aside as unsupported get another go.
CAPABILITY = 'scalar+buffer+record+world/2'
DEFAULT_CONFIG = dict(
    corpus='lab',
    workers=0,         # 0: one per processor the run may use (cpus.py: all but the owner's two cores). A number fixes it.
    # The ladder (owner's rules of 26 and 27 December 2026): three refusals and the next rung is asked; the last one may do research.
    # Codex is no longer a translator here (owner, 27 December 2026).
    # 0.6.0 (owner, 28 December 2026): the information comes first, the ladder is the last resort. Haiku with every fact of
    # the build in front of it is asked first; a stronger model is for what facts alone do not solve.
    routes=[dict(provider='claude', model='haiku', attempts=3),
            dict(provider='claude', model='sonnet', attempts=3), dict(provider='claude', model='opus', attempts=3),
            dict(provider='claude', model='fable', attempts=3), dict(provider='claude', model='fable', attempts=3, research=True)],
    lookup=True,       # every translator may read and search a folder of facts about its one function (translate.dossier)
    providers=dict(claude=dict(concurrency=2), ollama=dict(concurrency=1), replay=dict(concurrency=4)),
    mutants=8,
    min_inputs=150,
)


def load_config(out):
    cfg = json.loads(json.dumps(DEFAULT_CONFIG))
    p = Path(out) / 'config.json'
    if p.exists():
        try:
            user = json.loads(p.read_text())
            for k, v in user.items():
                if isinstance(v, dict) and isinstance(cfg.get(k), dict):
                    cfg[k].update(v)
                else:
                    cfg[k] = v
        except ValueError:
            pass   # an unreadable config never stops the engine: the defaults apply and status says so
    if not (isinstance(cfg.get('workers'), int) and cfg['workers'] > 0):
        from . import cpus
        cfg['workers'] = cpus.workers()
    return cfg


def weak_reason(stats):
    """Why a result that matches the C is not counted as verified, in the words the logs and the index show."""
    stable = stats.get('tune', 0) + stats.get('held', 0)
    if stats.get('unsteady'):
        return (f"the C is no steady judge of this function: asked again it took back {stats['unstable']} of its answers and kept {stable}; "
                'no translation can be shown right or wrong against it')
    if stats.get('unstable', 0) > stable:
        # Not the tests' fault: the C itself is not a steady judge here (28 Dec 2026: 57 results said "rejected only 8 of 8").
        return (f"the C gave a different answer on a second run for {stats['unstable']} inputs and a steady one for only {stable}; "
                f"tests rejected {stats['killed']} of {stats['mutants']} damaged copies")
    return f"tests rejected only {stats['killed']} of {stats['mutants']} damaged copies"


class Pipeline:
    def __init__(self, out, store, cfg=None, providers=None, processes=0):
        self.out, self.store = Path(out), store
        self.cfg = cfg or load_config(out)
        self.corpus = self.out / 'corpus' / self.cfg['corpus']
        self.units = oracles.Units(self.corpus, self.out / 'objcache')
        self.fns = {f['key']: f for f in census.load(self.corpus)}
        self.do = pool.Pool(self.units, processes) if processes else pool.Here(self.units)
        self.providers = providers or {}
        self.scratch = Path(os.environ.get('ANVIL_SCRATCH') or tempfile.gettempdir())
        self.calls = {}
        self._known, self._known_at, self._known_lock = {}, 0.0, threading.Lock()
        self.routes_id = hashlib.sha256(json.dumps([self.cfg['routes'], translate.PROMPT_VERSION], sort_keys=True).encode()).hexdigest()[:12]

    # ---- helpers ---------------------------------------------------------
    def provider(self, name):
        if name not in self.providers:
            self.providers[name] = translate.PROVIDERS[name](**{k: v for k, v in self.cfg['providers'].get(name, {}).items() if k != 'concurrency'})
        return self.providers[name]

    def work(self, key, label):
        d = self.scratch / (hashlib.sha256(f'{key}:{label}:{os.getpid()}'.encode()).hexdigest()[:20])
        shutil.rmtree(d, ignore_errors=True)
        d.mkdir(parents=True)
        return d

    def fn_text(self, rec):
        row = self.units.rows[rec['tu']]
        return census.load_i(self.corpus, row['i'])[rec['start']:rec['stop']].decode('utf8', 'replace')

    def kernel(self):
        try:
            return json.loads((Path(self.corpus) / 'meta.json').read_text()).get('kernel')
        except (OSError, ValueError):
            return None

    def accepted(self, rec, ctx, most=60_000, each=14_000):
        """[(name, key, rust)] of verified functions this one uses (its helpers and what it calls), its own file first."""
        with self._known_lock:
            if time.time() - self._known_at > 900:
                known = {}
                for it in self.store.select(state='verified', limit=10 ** 9):
                    r = it['data'].get('result') or {}
                    if r.get('rust'):
                        known.setdefault(it['key'].rpartition('::')[2], []).append((it['key'], r['rust']))
                self._known, self._known_at = known, time.time()
            known = self._known
        out, room = [], most
        for name in dict.fromkeys([*ctx.get('helpers', []), *ctx.get('externs', []), *rec.get('calls', [])]):
            hits = sorted(known.get(name, []), key=lambda h: (not h[0].startswith(rec['file'] + '::'), h[0]))
            if not hits or name == rec['name']:
                continue
            try:
                code = self.store.get(hits[0][1]).decode()
            except Exception:
                continue
            if len(code) <= min(each, room):
                out.append((name, hits[0][0], code)); room -= len(code)
        return out

    def card(self, rec, whole=False, helpers=None):
        """The function's fact card as text (facts.py), or '' when `anvil facts build` has not been run. Never a reason to fail."""
        try:
            from . import facts
            cards = facts.load(self.corpus)
            c = cards.get(rec['key'])
            text = facts.render(c, cards, most=10 ** 9 if whole else 14_000, helpers=helpers) if c else ''
            from . import smatch      # what a checker saw callers pass and the function return: marked unproven (smatch.py)
            more = smatch.render(smatch.load(self.corpus).get(rec['key']), rec)
            return text + ('\n' + more if text and more else more)
        except Exception:
            return ''

    def brief(self, item, d, rec, o):
        """(check.brief's result or None, its address in the store). Made once per function and kept; never a reason to fail."""
        if d.get('brief'):
            try:
                return self.store.get_json(d['brief']), d['brief']
            except Exception:
                pass
        w = self.work(item['key'], 'brief')
        try:
            b = self.do('brief', rec, w, o)
            return b, self.store.put_json(b)
        except Exception:
            return None, None
        finally:
            shutil.rmtree(w, ignore_errors=True)

    def route_state(self, i):
        return 'translate:' + self.cfg['routes'][i]['provider']

    def _route_id(self, i):
        """The name of one rung of the ladder alone, under today's prompt: the id a list of only that route has."""
        return hashlib.sha256(json.dumps([[self.cfg['routes'][i]], translate.PROMPT_VERSION], sort_keys=True).encode()).hexdigest()[:12]

    def _next_route(self, after, d):
        """The next rung above `after` this function has not already used up, or None. What it ran out on is in `tried`
        (single rungs) and `ran_out` (whole lists: a list of one rung has that rung's id)."""
        done = {*d.get('tried', []), *d.get('ran_out', [])}
        return next((i for i in range(after + 1, len(self.cfg['routes'])) if self._route_id(i) not in done), None)

    # ---- stages ----------------------------------------------------------
    def st_oracle(self, item, eng):
        rec = self.fns.get(item['key'])
        if rec is None:
            raise Unsupported('not in the census of corpus ' + self.cfg['corpus'])
        w = self.work(item['key'], 'oracle')
        try:
            o = self.do('oracle', rec, w, item['key'])
        finally:
            shutil.rmtree(w, ignore_errors=True)
        # What the C calls in other files, also through its inline helpers: the prompt shows only a prototype of those.
        o['callable'] = sorted(n for n in {*rec['calls'], *(o['live'] or [])} if n != rec['name'] and any(u in o['units'] for u in self.units.symbols.get(n, [])))
        data = dict(item['data'], oracle=self.store.put_json(o), stats=o['stats'], route=0, attempt=1, routes_id=self.routes_id, history=[])
        again = item['data'].get('again')
        if again:      # `anvil rebuild`: the stored translation is judged on the new inputs, no model is asked
            data.pop('again')
            return Step('check', data=dict(data, **again))
        return Step(self.route_state(0), data=data)

    def st_translate(self, item, eng):
        d = item['data']
        rec = self.fns[item['key']]
        route = self.cfg['routes'][d['route']]
        o = self.store.get_json(d['oracle'])
        ctx = context.gather(self.corpus, self.units.rows[rec['tu']], rec)
        prev = self.store.get(d['cand']).decode() if d.get('cand') and d.get('feedback') else None
        research = dict(kernel=self.kernel()) if route.get('research') else None
        name = route['provider']
        original = context.original(self.corpus, rec)
        brief, brief_at = self.brief(item, d, rec, o)
        related = self.accepted(rec, ctx)
        # Every refusal so far, in the checker's words (not the refused code): the one being repaired is shown apart.
        said = [h['said'] for h in d.get('history', []) if h.get('said')]
        if prev and said and d.get('feedback', '').startswith(said[-1][:200]):
            said = said[:-1]
        earlier = list(dict.fromkeys([*([d['earlier']] if d.get('earlier') and not said else []), *said]))[-8:]
        cap = self.cfg['providers'].get(name, {}).get('max_calls')
        if cap is not None and self.calls.get(name, 0) >= cap:
            # The owner's allowance is a resource like any other: when this run's share is spent the provider rests, the queue stays.
            raise Limited('provider:' + name, time.time() + 10 * 365 * 86400, f'this run was allowed {cap} calls to {name}')
        self.calls[name] = self.calls.get(name, 0) + 1
        w = self.work(item['key'], 'ask')
        lookup = bool(route.get('lookup', self.cfg.get('lookup'))) and name == 'claude'
        listing = ''
        if lookup:
            try:
                row = self.units.rows[rec['tu']]
                full = context.gather(self.corpus, row, rec, context.EVERYTHING, context.EVERYTHING, context.EVERYTHING)
                notes = '\n\n'.join(x for x in (translate.pointer_notes(o['contract']), translate.world_notes(o, full) if o['contract'].get('world') else '') if x)
                listing = translate.dossier(w, rec, original, full, census.load_i(self.corpus, row['i']), notes, brief, related, earlier, self.card(rec, whole=True, helpers=full['helpers']))
            except Exception:
                lookup, listing = False, ''       # the request still goes out, with what fits in it
        prompt = translate.build_prompt(rec, o, ctx, original, prev, d.get('feedback'), research, brief, related, earlier, listing, self.card(rec, helpers=ctx['helpers']))
        meta = dict(key=item['key'], attempt=d['attempt'], work=str(w), research=bool(route.get('research')), lookup=lookup)
        try:
            reply = self.provider(name).ask(prompt, route.get('model', ''), meta)
        finally:
            shutil.rmtree(w, ignore_errors=True)
        code = translate.extract_rust(reply, rec['name'])
        tok = d.get('tokens', [0, 0]); new = meta.get('tokens', [0, 0])
        data = dict(d, prompt_chars=len(prompt), **({'brief': brief_at} if brief_at else {}), tokens=[tok[0] + new[0], tok[1] + new[1]], calls=d.get('calls', 0) + 1)
        if meta.get('served_by'):
            data['served_by'] = meta['served_by']
        if meta.get('web'):
            old = d.get('web', [0, 0]); data['web'] = [old[0] + meta['web'][0], old[1] + meta['web'][1]]
        if not code:
            # Not an error of the machine: the model answered without a function. It costs that attempt.
            # What came instead is kept (0.6.0): three such refusals in a row could not be explained afterwards.
            data['no_code'] = (reply or '')[:600]
            return self._failed(item, data, 'reply', 'The reply contained no Rust function named `' + rec['name'] + '`. Reply with one ```rust block containing the complete translation.', None)
        data['cand'] = self.store.put(code)
        return Step('check', data=data)

    def st_check(self, item, eng):
        d = item['data']
        rec = self.fns[item['key']]
        o = self.store.get_json(d['oracle'])
        src = self.store.get(d['cand']).decode()
        w = self.work(item['key'], 'check')
        try:
            v = self.do('check', rec, w, o, src, self.cfg['mutants'])
        finally:
            shutil.rmtree(w, ignore_errors=True)
        if v.passed:
            # A rechecked candidate names its writer itself; the route it came from may be gone or mean another model now.
            route = d.get('written_by') or self.cfg['routes'][d['route']]
            result = dict(rust=d['cand'], provider=route['provider'], model=route.get('model', ''), route=d['route'], attempt=d['attempt'],
                          attempts_total=len(d.get('history', [])) + 1, tokens=d.get('tokens', [0, 0]), calls=d.get('calls', 0),
                          served_by=d.get('served_by', ''), **v['stats'])
            keep = {k: d[k] for k in ('oracle', 'stats', 'routes_id') if k in d}
            if not v['stats']['strong']:
                # Matches the C on every input, but the inputs could not tell it from damaged copies. Kept, not counted as verified.
                return Step('weak', data=dict(keep, result=result, history=d.get('history', [])),
                            reason=weak_reason(v['stats']), event='weak')
            return Step('verified', data=dict(keep, result=result, history=d.get('history', [])), event='verified')
        return self._failed(item, d, v['stage'], v['feedback'], d['cand'])

    def _failed(self, item, d, stage, feedback, cand):
        """One attempt is spent. Decide where the function goes next."""
        hist = d.get('history', []) + [dict(route=d['route'], attempt=d['attempt'], stage=stage, said=(feedback or '')[:900])]
        if d.get('written_by') or d['route'] >= len(self.cfg['routes']):
            # A stored result failed its recheck. The next answer is a new one: it starts on today's first route, with
            # the reason, and is credited to whoever writes it.
            if d.get('written_by') and cand:
                # A stored result shown wrong: which Rust it was, who wrote it and the checker's full words are kept
                # (explain.py); it is a control from now on (controls.py) and `anvil explain` has a model say what was wrong.
                from . import explain
                explain.shown_wrong(self.store, item['key'], cand, stage, feedback, d.get('written_by'))
            d = {k: v for k, v in d.items() if k not in ('written_by', 'tried')} | dict(route=0, attempt=0)
            f = self.fns.get(item['key'])      # from here on it is new work, not a recheck: its own place in the queue again
            self.store.prio(item['key'], -min(10 ** 6, f['stop'] - f['start']) if f else 0)
        route = self.cfg['routes'][d['route']]
        data = dict(d, history=hist, feedback=feedback)
        if cand:
            data['cand'] = cand
        if d['attempt'] < route['attempts']:
            data['attempt'] = d['attempt'] + 1
            return Step(self.route_state(d['route']), data=data)
        # No yes after this rung's attempts: the function climbs to the next rung it has not used up.
        data['tried'] = sorted({*d.get('tried', []), self._route_id(d['route'])})
        up = self._next_route(d['route'], data)
        if up is not None:
            # A fresh translator starts from the C alone, not from another model's mistakes.
            data.update(route=up, attempt=1)
            # ... but it is told what the checker said to every answer before (0.6.0; until then only the research rung, and
            # only the last one): functions went link, behaviour, link, behaviour through three models, each new one making
            # the mistake the one before had just been told about.
            data.pop('earlier', None)
            if feedback:
                data['earlier'] = feedback[:900]
            data.pop('feedback', None); data.pop('cand', None)
            return Step(self.route_state(up), data=data)
        stages = [h['stage'] for h in hist]
        # These are the routes it ran out on, whichever were configured when it was queued or sent back: only other
        # routes or another prompt are a new chance (_requeue_exhausted).
        data['routes_id'] = self.routes_id
        data['ran_out'] = sorted({*d.get('ran_out', []), self.routes_id})
        return Step('exhausted', data=data, reason='last failure: ' + stage + ' · attempts: ' + ', '.join(stages), event='exhausted')

    # ---- assembly --------------------------------------------------------
    def stages(self):
        st = {'new': Stage(self.st_oracle, resources=('tool:clang',), lease=1500),
              'check': Stage(self.st_check, resources=('tool:rustc',), lease=1500)}
        for name in {r['provider'] for r in self.cfg['routes']}:
            st['translate:' + name] = Stage(self.st_translate, resources=('provider:' + name,),
                                            concurrency=self.cfg['providers'].get(name, {}).get('concurrency', 1), lease=1200)
        return st

    def engine(self, revive=True, **kw):
        # Every new version of Anvil is a new method of study: whatever was set aside gets another go under it (owner's
        # rule of 27 December 2026), not only when the capability above is raised. No model is asked for that.
        from . import VERSION
        # The unverifiable (no test possible, unverifiable.py) get one go under every new version too, and those of the last
        # go that are settled are sorted: out of the category, or back into it with their reason.
        from . import unverifiable
        unverifiable.rename(self.store)
        unverifiable.settle(self.store, VERSION)
        if self.store.kv('capability') != f'{CAPABILITY} · anvil {VERSION}':
            unverifiable.retry(self.store, VERSION)
        eng = Engine(self.store, self.stages(), workers=self.cfg['workers'], capability=f'{CAPABILITY} · anvil {VERSION}', **kw)
        if revive:
            self._requeue_exhausted()
        return eng

    def _requeue_exhausted(self):
        """New routes or a new prompt are a new chance for everything that ran out of attempts."""
        for it in self.store.select(state='exhausted'):
            if self.routes_id not in (it['data'].get('routes_id'), *it['data'].get('ran_out', [])) and it['data'].get('oracle'):
                # It starts on the lowest rung it has not used up: three refusals by one model are not asked for again.
                up = self._next_route(-1, it['data'])
                if up is None:
                    continue
                data = {k: it['data'][k] for k in ('oracle', 'stats', 'ran_out', 'tried', 'brief') if k in it['data']}
                if it['data'].get('feedback'):
                    data['earlier'] = it['data']['feedback'][:900]
                data.update(route=up, attempt=1, routes_id=self.routes_id, history=it['data'].get('history', []))
                self.store.move(it['key'], self.route_state(up), data=data, event='requeued: routes changed')
