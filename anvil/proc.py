# SPDX-License-Identifier: GPL-2.0-only
"""Every external program goes through here. A call always has a time limit,
always runs in its own process group (so nothing it spawns survives), and a
missing or unrunnable tool is reported as an infrastructure fault of that
tool, never as a problem with the item being processed."""
import os, signal, subprocess
from .engine import Infra, Transient


class Result:
    def __init__(self, code, out, err, timed_out=False):
        self.code, self.out, self.err, self.timed_out = code, out, err, timed_out

    @property
    def ok(self):
        return self.code == 0 and not self.timed_out

    def text(self, limit=4000):
        return (self.err + self.out)[-limit:]


def run(argv, timeout, cwd=None, env=None, stdin=None, tool=None, binary=False, limit=32 * 1024 * 1024):
    tool = tool or os.path.basename(str(argv[0]))
    try:
        p = subprocess.Popen([str(a) for a in argv], cwd=cwd, env=env, stdin=subprocess.PIPE if stdin is not None else subprocess.DEVNULL,
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE, start_new_session=True)
    except (FileNotFoundError, PermissionError) as e:
        raise Infra('tool:' + tool, f'{tool} cannot be started: {e}') from e
    except OSError as e:  # EAGAIN, ENOMEM: the host is short of something right now
        raise Transient(f'{tool}: {e}') from e
    try:
        out, err = p.communicate(stdin, timeout=timeout)
        timed_out = False
    except subprocess.TimeoutExpired:
        timed_out = True
        try:
            os.killpg(p.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        out, err = p.communicate()
    finally:
        try:
            os.killpg(p.pid, signal.SIGKILL)  # stragglers in the group
        except (ProcessLookupError, PermissionError):
            pass
    out, err = out[:limit], err[:limit]
    if not binary:
        out, err = out.decode(errors='replace'), err.decode(errors='replace')
    # Signals that mean "the machine killed it", not "the input was wrong".
    if p.returncode in (-signal.SIGKILL,) and not timed_out:
        raise Transient(f'{tool} was killed (out of memory or scope limit)')
    return Result(p.returncode, out, err, timed_out)
