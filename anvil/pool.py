# SPDX-License-Identifier: GPL-2.0-only
"""Helper processes for the two stages that are mostly Python (making inputs, comparing answers).

Threads share one interpreter lock: with eight workers the engine used one core and the machine sat idle. The stages keep
their threads (leases, breakers and commits stay in one place) and hand the work itself to a process. A fault raised there
is raised again here as the same fault; a helper that dies costs its items one retry."""
import ctypes, multiprocessing, signal, threading, traceback
from concurrent.futures import ProcessPoolExecutor
from concurrent.futures.process import BrokenProcessPool
from pathlib import Path
from .engine import Fault, Infra, Limited, Transient, Unsupported, signature

_units = None


class HelperBug(Exception):
    """A bug in a stage, seen in a helper process. Keeps the identity of the original."""

    def __init__(self, sig, trace):
        super().__init__(trace); self.sig = sig


def _start(corpus, cache):
    global _units
    from . import oracle
    signal.signal(signal.SIGINT, signal.SIG_IGN)                    # the engine decides when to stop
    ctypes.CDLL(None).prctl(1, signal.SIGKILL, 0, 0, 0)             # PR_SET_PDEATHSIG: never outlive it
    _units = oracle.Units(corpus, cache)


def make_oracle(units, rec, work, key):
    from . import census, layout, oracle
    row = units.rows[rec['tu']]
    lay = layout.params(units.corpus, row, rec) if layout.needed(rec) else None
    text = census.load_i(units.corpus, row['i'])[rec['start']:rec['stop']].decode('utf8', 'replace')
    return oracle.build(rec, units, work, text, key=key, layouts=lay)


def judge(units, rec, work, o, src, mutants):
    from . import check
    return check.check(o, units, rec, src, work, mutants=mutants)


def brief(units, rec, work, o):
    from . import check
    return check.brief(o, units, rec, work)


JOBS = dict(oracle=make_oracle, check=judge, brief=brief)


def _do(job, args):
    try:
        return 'ok', JOBS[job](_units, *args)
    except Unsupported as e:
        return 'fault', (Unsupported, (str(e),))
    except Limited as e:
        return 'fault', (Limited, (e.resource, e.until, str(e)))
    except Infra as e:
        return 'fault', (Infra, (e.resource, str(e)))
    except Transient as e:
        return 'fault', (Transient, (str(e), e.retry_after))
    except Exception as e:
        return 'fault', (HelperBug, (signature(e), traceback.format_exc()))


class Here:
    """No helpers: the work happens in the calling thread. For tests and single checks."""

    def __init__(self, units):
        self.units = units

    def __call__(self, job, *args):
        return JOBS[job](self.units, *args)


class Pool:
    def __init__(self, units, workers):
        self.args, self.workers, self.lock, self.ex = (str(units.corpus), str(units.cache)), workers, threading.Lock(), None

    def _executor(self):
        with self.lock:
            if self.ex is None:
                self.ex = ProcessPoolExecutor(self.workers, mp_context=multiprocessing.get_context('forkserver'), initializer=_start, initargs=self.args)
            return self.ex

    def __call__(self, job, *args):
        ex = self._executor()
        try:
            kind, val = ex.submit(_do, job, args).result()
        except (BrokenProcessPool, RuntimeError) as e:      # RuntimeError: another thread has already closed the broken one
            with self.lock:
                if self.ex is ex:
                    self.ex = None
                    ex.shutdown(wait=False, cancel_futures=True)
            raise Transient(f'a helper process died: {e}') from e
        if kind == 'ok':
            return val
        cls, a = val
        raise cls(*a)

    def close(self):
        with self.lock:
            if self.ex is not None:
                self.ex.shutdown(wait=False, cancel_futures=True)
                self.ex = None
