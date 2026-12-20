"""Bounded observations about guest serial output. No recovery or validation decisions."""
import re


_INIT = re.compile(r'\[[ \t]*[0-9]{1,12}\.[0-9]{1,12}\] Run /init as init process\n')
_BEGIN = re.compile(r'KF BEGIN tag=(\S+) pid=(\S+) release=(\S+) cpus=(\S+) usable=([0-9]{1,20})')
_VALUE = re.compile(r'^KF6_EULER pid=[0-9]+ terms=[0-9]+ units=[0-9]+ value=([0-9]{217}) checksum=([0-9]{1,7})$', re.M)
_DONE = 'KF6_EULER_DONE'
_CHILD = 'KF CHILD /euler code=0 signal=0'
_PIECES = {
    'terms': r'\bterms=[0-9]+', 'units': r'\bunits=[0-9]+',
    'value': r'\bvalue=[0-9]+', 'checksum': r'\bchecksum=[0-9]+',
    'digits': r'[0-9]{32,}',
}


def _splits(text):
    """Inspect only the immediate neighbours of a timestamp. Never repair the recording."""
    fields = set()
    count = 0
    for message in _INIT.finditer(text):
        i, j = message.span()
        left = text[max(0, i - 512):i].rpartition('\n')[2]
        if not left:
            continue
        candidate = left + text[j:j + 512].partition('\n')[0]
        if candidate.startswith('KF6_EULER '):
            field = 'euler_value'
        elif candidate == _DONE:
            field = 'euler_done'
        elif candidate.startswith('KF CHILD /euler '):
            field = 'euler_child'
        elif _BEGIN.fullmatch(candidate):
            field = 'startup'
        else:
            continue
        fields.add(field)
        count += 1
    return count, sorted(fields)


def _startup(text, tag, slot, fields):
    count = text.count('KF BEGIN')
    if count > 1:
        return 'duplicate'
    if 'startup' in fields:
        return 'split'
    if not count:
        partial = re.search(r'pid=\d+ release=|^KF BEG|^BEGIN tag=', text, re.M)
        return 'fragment' if partial else 'absent'
    start = text.index('KF BEGIN')
    m = _BEGIN.fullmatch(text[start:start + 512].partition('\n')[0])
    if not m:
        return 'malformed'
    cores, mb = slot.get('cores'), slot.get('mb')
    if type(cores) is not int or type(mb) is not int:
        return 'unknown'
    if m.groups()[:4] != (tag, '1', '7.3.8-kf-pair', str(cores)):
        return 'mismatch'
    if int(m[5]) <= 1048576 * (64 + cores * mb):
        return 'memory'
    return 'embedded' if start and text[start - 1] != '\n' else 'exact'


def _fragments(text):
    # Other pi algorithms also print terms, units and long decimal strings.
    # Restrict loose matches to the interval where the child writes its result.
    start = max(text.find('KF6_MACHIN_DONE'), text.find('KF BEGIN'), 0)
    end = min((p for key in (_DONE, 'KF CHILD', 'KF ROUND', 'KF TAINT')
               if (p := text.find(key, start)) >= 0), default=len(text))
    region = '\n'.join(line for line in text[start:end].split('\n')
                       if not any(x in line for x in ('KF6_BBP', 'KF6_MACHIN', 'KF6_EULER ')))
    return sorted(name for name, pattern in _PIECES.items() if re.search(pattern, region))


def _checksum(text):
    line = _VALUE.search(text)
    if not line:
        return 'unavailable'
    value = 0
    for digit in line[1]:
        value = (value * 31 + int(digit)) % 1000003
    return 'consistent' if value == int(line[2]) else 'mismatch'


def inspect_serial(text, tag, slot):
    """Return counts and fixed labels only. Numeric evidence still requires runner.validate."""
    slot = slot if isinstance(slot, dict) else {}
    init_splits, fields = _splits(text)
    startup = _startup(text, tag, slot, fields)
    marker = text.count('KF6_EULER ')
    # Bound searches to one emitted record even if a damaged capture lost its line breaks.
    digits = [len(m[1]) for m in re.finditer(r'KF6_EULER [^\n]{0,384}?value=([0-9]+)', text)]
    done = len(re.findall('^' + _DONE + '$', text, re.M))
    child = len(re.findall('^' + _CHILD + '$', text, re.M))
    child_records = text.count('KF CHILD /euler ')
    round_prefix = 'KF ROUND tag=' + tag + ' '
    rounds = text.count('\n' + round_prefix) + int(text.startswith(round_prefix))
    expected = slot.get('rounds')
    if type(expected) is not int or not 1 <= expected <= 128:
        expected = None
    checksum = _checksum(text)
    fragments = _fragments(text)
    if not text.strip():
        kind, summary = 'empty', 'No recorded output. Euler remains unverified.'
    elif marker > 1 or text.count(_DONE) > 1 or child_records > 1:
        kind, summary = 'euler_duplicate', 'Repeated Euler records. The result is unverified.'
    elif any(name.startswith('euler_') for name in fields):
        kind, summary = 'euler_split', 'An init message overlaps the Euler output. The result is unverified.'
    elif not marker and fragments:
        kind, summary = 'euler_fragment', 'Possible Euler fragments without a recognizable value line. The result is unverified.'
    elif not marker:
        kind = 'euler_missing'
        summary = ('Euler completion and clean exit recorded. The value is missing and unverified.'
                   if done and child else 'Missing Euler value marker. The result is unverified.')
    elif not digits or digits[0] != 217 or checksum != 'consistent':
        kind, summary = 'euler_damaged', 'Incomplete or inconsistent Euler value record. The result is unverified.'
    elif not done:
        kind, summary = 'euler_incomplete', 'Missing Euler completion marker. The result is unverified.'
    elif not child:
        kind, summary = 'euler_exit', 'No clean Euler child exit recorded. The result is unverified.'
    elif startup != 'exact':
        kind, summary = 'startup', 'Euler output recorded. PID 1 startup could not be verified.'
    elif expected is not None and rounds != expected:
        kind, summary = 'rounds', 'Euler output recorded. The number of recorded worker rounds differs from the plan.'
    else:
        kind, summary = 'recorded', 'Euler records present. This inspection gives no numerical or boot credit.'
    return dict(kind=kind, summary=summary, startup=startup, marker=marker, value=len(digits),
                done=done, child=child, child_records=child_records, rounds=rounds,
                expected_rounds=expected, init_splits=init_splits, split_fields=fields,
                fragments=fragments, checksum=checksum, value_digits=digits[0] if digits else 0)
