"""A-UNT3: can a solver (KLEE 3.2, LLVM 18) find inputs for functions that reject generated ones? A trial, in the sandbox,
nothing installed: KLEE is built in RAM (/ram/klee, the essentials kept in the chat's scratch folder).
    python3 -B evidence/anvil-unt/klee_try.py OUT.json SECONDS KEY...
Per function: its unit is compiled to LLVM bitcode by clang 18 (`__typeof_unqual__`, which clang 18 lacks, read as
`__typeof__`), every number argument is made symbolic, every pointer argument points at 4,096 symbolic bytes, every
function the unit does not define answers a symbolic number (or NULL / a fresh symbolic object for a pointer), every
variable it does not define is zero. KLEE then walks the paths of the function for SECONDS.
Counted: paths on which the C returned (each is an input KLEE can print), paths that ended in an error and why, and
the branches reached. What this does NOT do: turn KLEE's inputs into Anvil's (the objects are not the contract's).
Written with AI assistance (Claude)."""
import sys, os, json, re, subprocess, sqlite3, tempfile, collections, shutil
from pathlib import Path
sys.path.insert(0, os.getcwd())
K = Path(os.environ.get('KLEE_HOME', '/ram/klee'))
ENV = dict(os.environ, LD_LIBRARY_PATH=f'{K}/compat:{K}/z3/usr/lib')
CLANG, DIS, KLEE = K / 'llvm/bin/clang-18', K / 'llvm/bin/llvm-dis', K / 'build3/bin/klee'      # clang: the prebuilt 18.1.8; KLEE: built here against LLVM 18.1.8 built here (the prebuilt libraries do not fit this system's C++ library)
SIZE = 4096
PRE = '''
declare void @klee_make_symbolic(ptr, i64, ptr)
declare noalias ptr @malloc(i64)
@anvil.n = private constant [2 x i8] c"s\\00"
define internal ptr @anvil_obj() {
  %p = call ptr @malloc(i64 SIZE)
  call void @klee_make_symbolic(ptr %p, i64 SIZE, ptr @anvil.n)
  ret ptr %p
}
define internal i64 @anvil_num() {
  %a = alloca i64
  call void @klee_make_symbolic(ptr %a, i64 8, ptr @anvil.n)
  %v = load i64, ptr %a
  ret i64 %v
}
define internal void @anvil_memset(ptr %d, i8 %v, i64 %n, i1 %vol) {
entry:
  br label %loop
loop:
  %i = phi i64 [ 0, %entry ], [ %j, %body ]
  %c = icmp ult i64 %i, %n
  br i1 %c, label %body, label %end
body:
  %p = getelementptr i8, ptr %d, i64 %i
  store i8 %v, ptr %p
  %j = add i64 %i, 1
  br label %loop
end:
  ret void
}
define internal void @anvil_memcpy(ptr %d, ptr %s, i64 %n, i1 %vol) {
entry:
  br label %loop
loop:
  %i = phi i64 [ 0, %entry ], [ %j, %body ]
  %c = icmp ult i64 %i, %n
  br i1 %c, label %body, label %end
body:
  %q = getelementptr i8, ptr %s, i64 %i
  %b = load i8, ptr %q
  %p = getelementptr i8, ptr %d, i64 %i
  store i8 %b, ptr %p
  %j = add i64 %i, 1
  br label %loop
end:
  ret void
}
define internal ptr @anvil_ptr() {
  %n = call i64 @anvil_num()
  %z = icmp eq i64 %n, 0
  br i1 %z, label %null, label %obj
null:
  ret ptr null
obj:
  %p = call ptr @anvil_obj()
  ret ptr %p
}
'''.replace('SIZE', str(SIZE))


def split_args(s):
    out, depth, cur = [], 0, ''
    for ch in s:
        if ch in '([{<':
            depth += 1
        elif ch in ')]}>':
            depth -= 1
        if ch == ',' and depth == 0:
            out.append(cur.strip()); cur = ''
        else:
            cur += ch
    return out + ([cur.strip()] if cur.strip() else [])


def value(ty, n):
    """IR lines that put a symbolic value of type `ty` into %v{n}; None if the type is not handled."""
    if ty == 'ptr':
        return [f'  %v{n} = call ptr @anvil_obj()']
    m = re.fullmatch(r'i(\d+)', ty)
    if m and int(m.group(1)) <= 64:
        return [f'  %w{n} = call i64 @anvil_num()', f'  %v{n} = trunc i64 %w{n} to {ty}' if ty != 'i64' else f'  %v{n} = add i64 %w{n}, 0']
    return None


def harness(ll, name):
    m = re.search(r'^define (?:[\w()]+ )*?((?:ptr|void|i\d+|\{[^}]*\}|%[\w.]+)) @' + re.escape(name) + r'\((.*?)\)[^\n]*\{$', ll, re.M)
    if not m:
        return None, 'the function has no body in the bitcode (folded into its callers)'
    ret, args = m.group(1), split_args(m.group(2))
    L, call = ['define i32 @anvil_klee_main() {'], []
    for n, a in enumerate(args):
        if a == '...':
            continue
        ty = a.split()[0]
        v = value(ty, n)
        if v is None:
            return None, 'an argument of a type the trial does not make symbolic: ' + ty
        L += v; call.append(f'{ty} %v{n}')
    L += [f'  call {ret} @{name}({", ".join(call)})' if ret == 'void' else f'  %r = call {ret} @{name}({", ".join(call)})', '  ret i32 0', '}']
    stubs = []
    for d in re.finditer(r'^declare (?:[\w()]+ )*?((?:ptr|void|i\d+)) @([\w.$]+)\((.*?)\)[^\n]*$', ll, re.M):
        rt, fn, ps = d.groups()
        if fn.startswith(('llvm.', 'klee_', 'anvil_')) or fn == 'malloc':
            continue
        ps = ', '.join(re.sub(r'\s+(noundef|nonnull|signext|zeroext|noalias|nocapture|readonly|writeonly|returned|inreg|immarg|align \d+|dereferenceable\(\d+\)|dereferenceable_or_null\(\d+\)|byval\([^)]*\)|sret\([^)]*\)|captures\([^)]*\))', '', p) for p in split_args(ps))
        body = '  ret void' if rt == 'void' else '  %r = call ptr @anvil_ptr()\n  ret ptr %r' if rt == 'ptr' else \
            f'  %w = call i64 @anvil_num()\n  %r = trunc i64 %w to {rt}\n  ret {rt} %r' if rt != 'i64' else '  %r = call i64 @anvil_num()\n  ret i64 %r'
        stubs.append((d.group(0), f'define internal {rt} @{fn}({ps}) {{\n{body}\n}}'))
    for old, new in stubs:
        ll = ll.replace(old + '\n', new + '\n', 1)
    ll = re.sub(r'^(@\S+ = )external ((?:dso_local |hidden |thread_local(?:\(\w+\))? )*)(?:global|constant) (.+?)((?:, (?:align|section|!)\b.*)?)$', r'\1\2global \3 zeroinitializer\4', ll, flags=re.M)
    # KLEE 3.2 does not run these intrinsics in a freestanding module: plain loops in their place (the copy runs forward)
    ll = re.sub(r'@llvm\.memset\.p0\.i64\(', '@anvil_memset(', ll)
    ll = re.sub(r'@llvm\.mem(?:cpy|move)\.p0\.p0\.i64\(', '@anvil_memcpy(', ll)
    ll = re.sub(r'^declare void @anvil_mem(?:set|cpy)\(.*$', '', ll, flags=re.M)
    return ll + PRE + '\n'.join(L) + '\n', ''


def one(key, secs, units, corpus, fns):
    from anvil import oracle as O, census
    rec = fns[key]; row = units.rows[rec['tu']]; out = dict(key=key)
    T = Path(tempfile.mkdtemp(prefix='klee.', dir='/ram/kt'))
    try:
        (T / 'u.i').write_bytes(census.load_i(corpus, row['i']).replace(b'__typeof_unqual__', b'__typeof__'))
        fl = [f for f in O.flags(row) if f != '-fexperimental-late-parse-attributes' and not f.startswith(('-fstrict-flex-arrays', '-fms-anonymous'))]
        r = subprocess.run([CLANG, '-x', 'cpp-output', '-c', '-w', '-emit-llvm', '-O0', '-Xclang', '-disable-O0-optnone', '-fno-pic', '-fno-stack-protector', '-mno-red-zone',
                            '-fms-extensions', *fl, '-o', T / 'u.bc', T / 'u.i'], capture_output=True, text=True, env=ENV)
        if r.returncode:
            out['stopped'] = 'clang 18 does not compile the unit: ' + next((l.split('error: ')[1] for l in r.stderr.split('\n') if 'error: ' in l), '?')[:120]; return out
        # __builtin_constant_p and __builtin_object_size are left as intrinsics at -O0; KLEE knows neither
        subprocess.run([K / 'llvm/bin/opt', '-passes=lower-constant-intrinsics', T / 'u.bc', '-o', T / 'u2.bc'], check=True, env=ENV)
        subprocess.run([DIS, T / 'u2.bc', '-o', T / 'u.ll'], check=True, env=ENV)
        ll, why = harness((T / 'u.ll').read_text(), rec['name'])
        if ll is None:
            out['stopped'] = why; return out
        (T / 'h.ll').write_text(ll)
        r = subprocess.run([KLEE, '--entry-point=anvil_klee_main', f'--max-time={secs}s', '--max-memory=3000', f'--output-dir={T}/out', '--external-calls=none',
                            '--max-tests=500', '--watchdog', T / 'h.ll'], capture_output=True, text=True, env=ENV, timeout=secs + 120)
        info = r.stderr
        m = re.search(r'completed paths = (\d+)', info); t = re.search(r'generated tests = (\d+)', info)
        if not m:
            out['stopped'] = 'KLEE did not run it: ' + (re.findall(r'(?:ERROR|error): .*', info) or [info[-200:]])[0][:200]; return out
        errs = collections.Counter()
        for e in (T / 'out').glob('*.err'):
            txt = e.read_text(errors='replace'); first = txt.split('\n')[0]
            if 'intrinsic' in first:      # which one: it stands in the stack lines or the info
                m2 = re.search(r'llvm\.[\w.]+', txt) or re.search(r'llvm\.[\w.]+', info.split('unimplemented intrinsic:', 1)[-1] if 'unimplemented intrinsic:' in info else '')
                first += ' ' + (re.sub(r'\.(i\d+|p\d+\w*)+$', '', m2.group(0)) if m2 else '')
            errs[re.sub(r'0x[0-9a-f]+|\d+', 'N', first.replace('Error: ', ''))[:80]] += 1
        clean = len(list((T / 'out').glob('*.ktest'))) - sum(errs.values())
        st = {}
        try:
            db = sqlite3.connect(T / 'out' / 'run.stats'); cur = db.execute('SELECT * FROM stats ORDER BY rowid DESC LIMIT 1')
            st = dict(zip([c[0] for c in cur.description], cur.fetchone()))
        except Exception:
            pass
        out.update(paths=int(m.group(1)), tests=int(t.group(1)) if t else None, clean_inputs=max(clean, 0), errors=dict(errs),
                   branches_both=st.get('FullBranches'), branches_one=st.get('PartialBranches'), halted='HaltTimer' in info or 'max-time' in info)
    except subprocess.TimeoutExpired:
        out['stopped'] = 'KLEE did not come back in time'
    except Exception as e:
        out['stopped'] = type(e).__name__ + ': ' + str(e)[:200]
    finally:
        shutil.rmtree(T, ignore_errors=True)
    return out


if __name__ == '__main__':
    from anvil import oracle as O, census
    from concurrent.futures import ThreadPoolExecutor
    out, secs, keys = sys.argv[1], int(sys.argv[2]), sys.argv[3:]
    Path('/ram/kt').mkdir(exist_ok=True)
    corpus = Path('out/anvil/corpus/lab'); units = O.Units(corpus, Path('/ram/kt/objcache')); fns = {f['key']: f for f in census.load(corpus)}
    rows = []
    with ThreadPoolExecutor(int(os.environ.get('JOBS', 8))) as ex:
        for r in ex.map(lambda k: one(k, secs, units, corpus, fns), keys):
            rows.append(r); json.dump(rows, open(out, 'w'), indent=1)
            print(r['key'].split('::')[1], '|', r.get('stopped') or f"paths {r['paths']}, clean inputs {r['clean_inputs']}, branches both ways {r['branches_both']} one way {r['branches_one']}, errors {r['errors']}", flush=True)
    ran = [r for r in rows if 'paths' in r]
    print(f"\n{len(rows)} functions: KLEE ran {len(ran)}; found at least one input on which the C returns for {sum(r['clean_inputs'] > 0 for r in ran)}")
    for k, n in collections.Counter(re.sub(r':.*', '', r['stopped']) for r in rows if 'stopped' in r).most_common(): print(f'  not run, {n}: {k}')
    e = collections.Counter()
    for r in ran:
        for k in r['errors']: e[k] += 1
    for k, n in e.most_common(10): print(f'  functions with a path that ended in: {n}: {k}')
