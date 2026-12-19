"""Independent host regression for the size-optimized pilot. No Kbuild or boot credit."""
import ctypes
import os
import re
import subprocess
import tempfile
from decimal import Decimal, localcontext
from pathlib import Path

PILOT = Path(__file__).resolve().parents[1] / 'pilot'
RUSTC = os.environ.get('RUSTC', 'rustc')
MATH = ['int_pow', 'int_sqrt', 'num_digits']


def require(ok, detail):
    if not ok:
        raise ValueError(detail)


def read(*cmd):
    return subprocess.check_output(cmd, text=True)


def check_symbols(obj, expected, imports=()):
    names = [s.split()[-1] for s in read('nm', '-g', '--defined-only', obj).splitlines() if s.strip()]
    need = [s.split()[-1] for s in read('nm', '-u', obj).splitlines() if s.strip()]
    require(sorted(names) == sorted(expected), f'{obj.name} expected {expected}, got {names}')
    require(sorted(need) == sorted(imports), f'{obj.name} unexpected dependencies {need}')
    require(not re.search(r'\s+callq?\s+', read('objdump', '-d', obj)), f'{obj.name} has calls')


def pi():
    with localcontext() as ctx:
        ctx.prec = 160
        def arctan(n):
            return sum(Decimal((-1)**i) / ((2*i+1)*Decimal(n)**(2*i+1)) for i in range(135))
        return str(16*arctan(5)-4*arctan(239)).replace('.', '')[:129].encode()


def validate_math(obj, tmp):
    so = tmp/'probe.so'
    subprocess.run(['gcc', '-shared', '-nostdlib', '-Wl,-z,defs', '-o', so, obj], check=True)
    call = ctypes.CDLL(str(so)).kf_bbp
    call.argtypes = (ctypes.c_void_p, ctypes.c_uint32)
    call.restype = ctypes.c_int
    digits = pi()
    full = None
    for cap in [*range(258), 0xffffffff]:
        w = (ctypes.c_uint32*132)()
        want = -3 if cap < 180 else (0 if cap <= 256 else -1)
        require(call(ctypes.byref(w), cap) == want, f'cap {cap}')
        if not want:
            data = bytes(w)
            require((w[75], w[76]) == (180, 1449) and data[308:437] == digits and data[525] == 0,
                    'BBP result or bound differs')
            if full is None:
                full = data
            require(full == data, 'cap changed the successful result')
    for i in (0, 24, 25, 49, 75, 76):
        w = (ctypes.c_uint32*132)()
        w[i] = 1
        require(call(ctypes.byref(w), 256) == (-1 if i >= 75 else -2), f'invalid initial word {i}')
    print('PASS BBP 265 cases and independent Machin prefix through 128 decimal places')


def run():
    print(read(RUSTC, '-V').strip())
    sources = [('bbp', 'bbp', ['kf_bbp']), ('math', 'corrected', MATH),
               ('candidate', 'foundry/candidate', MATH), ('crc16', 'crc16', ['crc16']),
               ('crc7_be', 'crc7_be', ['crc7_be'])]
    with tempfile.TemporaryDirectory() as folder:
        tmp = Path(folder)
        for name, source, expected in sources:
            obj = tmp/('foundry_'+name+'.o')
            subprocess.run([RUSTC, '--edition=2021', '--crate-type=rlib', '--crate-name', obj.stem,
                            '-Wunreachable-pub', '-Dwarnings', '-Copt-level=s', '-Cpanic=abort', '-Coverflow-checks=y', '-Cdebug-assertions=n',
                            '-Ccodegen-units=1', '-Csymbol-mangling-version=v0', '-Cembed-bitcode=n',
                            '-Clto=n', '--emit=obj='+str(obj), PILOT/(source+'.rs')], check=True)
            check_symbols(obj, expected)
            print('PASS', obj.name, ', '.join(expected), 'no imports or calls')
            if name == 'bbp':
                validate_math(obj, tmp)
    print('Host regression only. Native Kbuild and qualification remain separate. HOLD.')


if __name__ == '__main__':
    run()
