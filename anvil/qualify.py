# SPDX-License-Identifier: GPL-2.0-only
"""Integration: put many verified functions into one kernel image, boot it,
and when the image fails find the guilty function automatically.

One boot per function does not scale to tens of thousands of functions, and
one failed boot must never stop the line. So:

  * Functions are qualified in batches. A clean boot qualifies the whole batch
    and the next batch is twice as large; a failure halves it.
  * A failed boot is first compared with a boot of the already-qualified base.
    If the base fails too, the harness or the host is at fault: nobody is
    blamed, the backend's breaker rests, the batch is tried again later.
  * Otherwise the batch is bisected. Good halves join the base at once; a
    single function that fails on top of the base is quarantined with its
    evidence, and everything else in the batch is still qualified.
  * A failure that does not repeat is a flake: counted, never credited as a
    pass on a single boot, never blamed on a function.

The backend is anything with trial(frozenset_of_keys) -> True/False that
raises engine.Infra when it cannot run at all. The real backend builds and
boots a kernel; the tests use a simulated one."""
from .engine import Infra


class Qualifier:
    def __init__(self, backend, base=(), start=8, largest=256, confirm=2, on_event=None):
        self.backend, self.base = backend, set(base)
        self.size, self.largest, self.confirm = start, largest, confirm
        self.quarantined = {}
        self.trials = self.flakes = 0
        self.on_event = on_event or (lambda *a: None)

    def _trial(self, keys):
        self.trials += 1
        return bool(self.backend.trial(frozenset(keys)))

    def _passes(self, extra):
        """True only if the image with base+extra passes `confirm` boots in a row. A boot that fails gets one more round; if
        that round is clean the failure was a flake. A single lucky boot never qualifies anything."""
        keys = self.base | set(extra)
        for attempt in range(2):
            if all(self._trial(keys) for _ in range(self.confirm)):
                if attempt:
                    self.flakes += 1
                    self.on_event('flake', sorted(extra))
                return True
        return False

    def _base_ok(self):
        return self._passes(())

    def qualify(self, pending):
        """Process the whole queue. Returns the set of newly qualified keys. Raises Infra only if the base image itself is broken."""
        queue, done = list(pending), set()
        while queue:
            batch, queue = queue[:self.size], queue[self.size:]
            if self._passes(batch):
                self._accept(batch, done)
                self.size = min(self.largest, self.size * 2)
                continue
            if not self._base_ok():
                raise Infra('qualify:backend', 'the already-qualified base image fails: the harness or host is at fault, no function is blamed')
            self.size = max(1, self.size // 2)
            self._bisect(batch, done)
        return done

    def _accept(self, keys, done):
        self.base |= set(keys); done |= set(keys)
        self.on_event('qualified', sorted(keys))

    def _bisect(self, batch, done):
        """`batch` fails on top of the base. Good halves join the base as they are found, so a function that only
        clashes with another one is caught as "fails on top of the base that now contains its partner"."""
        if len(batch) == 1:
            self.quarantined[batch[0]] = 'image fails when this function is added to the qualified base'
            self.on_event('quarantine', batch)
            return
        mid = len(batch) // 2
        for half in (batch[:mid], batch[mid:]):
            if self._passes(half):
                self._accept(half, done)
            else:
                self._bisect(half, done)
