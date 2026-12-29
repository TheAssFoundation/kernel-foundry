# SPDX-License-Identifier: GPL-2.0-only
"""Who paused Anvil, when, why and from what (owner, 29 December 2026).

The pause file used to hold the words "paused by owner" whoever wrote it. Twice a pause was found that nobody in
the room had asked for, and nothing said whether a person, this agent or another one had set it. Now the file is a
record: the time, the reason given, the way it was set (the command or the key in `anvil watch`) and the chain of
programs that led to the call; an AssCode chat and turn are named when the call came from one. Every pause and every
resume is also appended to `pause-log.jsonl`, so the answer survives the resume.

A pause is one thing, the engine's guard is another: the guard lowers the number of workers by itself while memory is
short and raises it again; it writes no pause file and needs no resume."""
import json, os, re, time
from pathlib import Path

AGENTS = ('claude', 'opencode', 'codex', 'asscode')


def chain(pid=None, most=10):
    """The calling programs, nearest first: [(pid, name, command line cut short)]. Arguments are kept to the first 160
    characters: enough to tell a chat from a terminal, short enough not to carry what does not belong in a log."""
    out, pid = [], pid or os.getppid()
    while pid > 1 and len(out) < most:
        try:
            stat = Path(f'/proc/{pid}/stat').read_text()
            name = stat[stat.index('(') + 1:stat.rindex(')')]
            ppid = int(stat[stat.rindex(')') + 2:].split()[1])
            cmd = Path(f'/proc/{pid}/cmdline').read_bytes().replace(b'\0', b' ').decode(errors='replace').strip()
        except (OSError, ValueError):
            break
        out.append([pid, name, cmd[:160]])
        pid = ppid
    return out


def who(ch=None, tty=None, env=None):
    """One line saying what kind of caller this was."""
    ch = chain() if ch is None else ch
    env = os.environ if env is None else env
    for pid, name, cmd in ch:
        m = re.search(r'/chats/chat-(\d+)/turns/(\d+)', cmd)
        if m:
            return f'an agent in AssCode, chat {m.group(1)}, turn {m.group(2)}'
    if env.get('ASSCODE_ACTION_ID'):
        return 'an agent in AssCode'
    for pid, name, cmd in ch:
        if any(a in name.lower() for a in AGENTS):
            return f'an agent ({name}, process {pid})'
    for pid, name, cmd in ch:
        if 'foundry-lab' in cmd and 'standby.py' in cmd:
            return f'the Foundry lab (its controller, process {pid})'
    if tty is None:
        try:
            tty = os.ttyname(0)
        except OSError:
            tty = ''
    if tty:
        return f'a person at a terminal ({tty})'
    return 'a script or service (' + (ch[0][1] if ch else 'no parent found') + ')'


def _log(path, row):
    with open(Path(path).parent / 'pause-log.jsonl', 'a') as f:
        f.write(json.dumps(row) + '\n')


def set(path, why='', how='anvil pause', now=None):
    """Write the pause. An existing pause stays as it is (who set it first is the answer wanted); the new call is logged."""
    path = Path(path); now = now or time.time(); ch = chain()
    rec = dict(at=now, at_text=time.strftime('%Y-%m-%d %H:%M:%S %z', time.localtime(now)), why=why.strip() or 'no reason given', how=how,
               who=who(ch), chain=ch, cwd=os.getcwd(), user=os.environ.get('USER', ''))
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        _log(path, dict(rec, event='pause asked again'))
        return read(path), False
    tmp = path.with_name(f'.pause.{os.getpid()}')
    tmp.write_text(json.dumps(rec, indent=1) + '\n'); os.replace(tmp, path)
    _log(path, dict(rec, event='pause'))
    return rec, True


def lift(path, how='anvil resume', now=None):
    """Remove the pause; the log keeps who lifted it and what it was. Returns the pause that was there, or None."""
    path = Path(path); was = read(path); now = now or time.time()
    if was is None:
        return None
    ch = chain()
    path.unlink(missing_ok=True)
    _log(path, dict(event='resume', at=now, at_text=time.strftime('%Y-%m-%d %H:%M:%S %z', time.localtime(now)), how=how, who=who(ch), chain=ch,
                    paused_for=round(now - was.get('at', now)), was={k: was.get(k) for k in ('at_text', 'why', 'who', 'how')}))
    return was


def read(path):
    """The pause as a record, or None. A file from before this record existed (plain words) says so."""
    path = Path(path)
    try:
        text = path.read_text(); at = path.stat().st_mtime
    except OSError:
        return None
    try:
        rec = json.loads(text)
        if isinstance(rec, dict) and 'at' in rec:
            return rec
    except ValueError:
        pass
    return dict(at=at, at_text=time.strftime('%Y-%m-%d %H:%M:%S %z', time.localtime(at)), why='not recorded', how='not recorded',
                who='unknown: written without a record (' + text.strip()[:60] + ')', chain=[])


def line(rec, now=None):
    """`paused since 04:13:05 (3 h 55 min) by an agent in AssCode, chat 17…, turn 63, with anvil pause: reason`"""
    if rec is None:
        return ''
    n = int((now or time.time()) - rec.get('at', 0))
    age = f'{n // 3600} h {n % 3600 // 60} min' if n >= 3600 else f'{n // 60} min' if n >= 60 else f'{n} s'
    return f"paused since {rec.get('at_text', '?')} ({age}) by {rec.get('who', '?')}, with {rec.get('how', '?')}: {rec.get('why', '?')}"
