# SPDX-License-Identifier: GPL-2.0-only
"""The small world a function needs when it is more than its arguments (tier T3).

Most kernel functions read globals, follow pointers several objects deep and call code in other files. Here all of that
becomes input and output of the test:

  * a global the function can reach is one more object: filled before every call, compared after it;
  * an object behind a pointer the code follows exists, with the fields the code names filled like integer arguments;
  * a call that leaves the function's own file goes to a stub. The stub writes down the name, the arguments and the state of
    memory at that moment, and answers from the input ("tape"). A translation must make the same calls in the same order;
  * a privileged instruction (cli, wrmsr, in, mov cr3) faults in a process: the driver writes it down and steps over it.

The function's own file stays the real C. What is reachable is read from the compiler's syntax tree and confirmed by the
linker; what cannot be named or typed makes the function unsupported, with the reason."""
import json, re
from pathlib import Path
from clang.cindex import CursorKind as K, StorageClass, TypeKind as T
from . import census, context, contract as contracts, layout
from .engine import Unsupported, Transient

VERSION = 2       # 2: in the hash of an object a word of 0 is no longer a word of 1 (worlddrv.py, canon)
MAX_DEPTH, MAX_NODES, MAX_ROOTS = 4, 48, 160      # objects in all; arguments and globals always get theirs
MAX_NODE, MAX_WORLD = 512 * 1024, 1024 * 1024
MAX_LEAVES, MAX_HOT = 6000, 160
MAX_STUBS, MAX_STATE = 200, 90
BLOB = 64
TAPE = 12                 # answers stubs may use per call of the function; then they repeat
VAR = '__anvil_var_'

# Messages have no effect the kernel's own code can see. They answer 0 and are not recorded (rule 6 of the prompt).
QUIET = re.compile(r'^(_printk|_printk_deferred|__warn_printk|_dev_\w+|dev_printk\w*|dev_vprintk\w*|__dynamic_\w+|dump_stack\w*|___ratelimit|'
                   r'__printk_ratelimit|warn_slowpath\w*|print_hex_dump\w*|__pr_\w+|printk_\w+|netdev_\w*printk|add_taint)$')
# Entry points with a calling convention of their own, used from inline assembly. Same registers in, same out.
ASM = {
    '__sw_hweight32': 'popcntl %edi,%eax; ret', '__sw_hweight64': 'popcntq %rdi,%rax; ret',
    '__clear_pages_unrolled': 'xorl %eax,%eax; rep stosb; ret', 'rep_movs_alternative': 'rep movsb; ret', 'rep_stos_alternative': 'rep stosb; ret',
    **{f'__get_user_{n}{s}': f'{op}; xorl %eax,%eax; ret' for n in ('', 'nocheck_')
       for s, op in (('1', 'movzbl (%rax),%edx'), ('2', 'movzwl (%rax),%edx'), ('4', 'movl (%rax),%edx'), ('8', 'movq (%rax),%rdx'))},
    **{f'__put_user_{n}{s}': f'{op}; xorl %ecx,%ecx; ret' for n in ('', 'nocheck_')
       for s, op in (('1', 'movb %al,(%rcx)'), ('2', 'movw %ax,(%rcx)'), ('4', 'movl %eax,(%rcx)'), ('8', 'movq %rax,(%rcx)'))},
}
# Called from inline assembly like a function that touches no register at all; the call itself is recorded.
THUNK = ('preempt_schedule_thunk', 'preempt_schedule_notrace_thunk')


def mine(d):
    """Does this unit hold the thing itself? `static int x;` without a value is only a tentative definition to clang."""
    return d.is_definition() or d.kind == K.VAR_DECL and d.storage_class != StorageClass.EXTERN


# ---- what the code can reach ------------------------------------------------
class Reach:
    """Everything the function reaches inside its own unit: functions, variables, the names of all fields used."""

    def __init__(self, corpus, row, rec):
        self.src, self.tu = context._parse(corpus, row)
        self.decls, self.target = {}, None
        for c in self.tu.cursor.get_children():
            if c.kind in (K.FUNCTION_DECL, K.VAR_DECL) and c.spelling:
                old = self.decls.get(c.spelling)
                if old is None or c.is_definition() or not old.is_definition() and (mine(c) or not mine(old)):
                    self.decls[c.spelling] = c
                if c.kind == K.FUNCTION_DECL and c.is_definition() and c.spelling == rec['name'] and c.extent.start.offset == rec['start']:
                    self.target = c
        if self.target is None:
            raise LookupError('function not found in its unit: ' + rec['key'])
        self.fields, self.funcs, self.vars, self.taken = set(), set(), {}, set()
        self.inside = {}     # (function, parameter) -> (record type, member, byte): the pointer is to a member, container_of() finds the whole
        self.entries = {}    # name of a list head (variable or field) -> (type of its entries, byte of the link in them)
        self.passed = {}     # (function, position) -> parameter of the target handed on there
        self.gives = {}      # function returning a `void *` -> the field or call it comes from
        self.casts = {}      # what a `void *` really is: ('PARM', name), ('FIELD', name) or ('CALL', name) -> the type the code gives it
        todo, seen = [self.target], {self.target.extent.start.offset}
        while todo:
            cur = todo.pop()
            if len(seen) > 2500:
                raise Unsupported('reaches more than 2500 functions of its own file')
            callee, fname = set(), cur.spelling if cur.kind == K.FUNCTION_DECL else ''
            for c in cur.walk_preorder():
                k = c.kind
                if k in (K.UNEXPOSED_EXPR, K.CSTYLE_CAST_EXPR):
                    self.cast(c, cur == self.target)
                    if k == K.CSTYLE_CAST_EXPR and fname:
                        self.container(c, cur, fname)
                if k == K.RETURN_STMT and fname and cur.result_type.get_canonical().kind == T.POINTER and cur.result_type.get_canonical().get_pointee().kind == T.VOID:
                    e = self.bare(c)
                    if e is not None and e.kind in (K.MEMBER_REF_EXPR, K.CALL_EXPR) and e.spelling:
                        self.gives.setdefault(fname, ('FIELD' if e.kind == K.MEMBER_REF_EXPR else 'CALL', e.spelling))
                if k == K.MEMBER_REF_EXPR:
                    self.fields.add(c.spelling)
                elif k == K.CALL_EXPR:
                    first = next(iter(c.get_children()), None)
                    if first is not None:
                        callee.add(first.extent.start.offset)
                    if cur == self.target:
                        for i, a in enumerate(c.get_arguments()):
                            t = re.sub(r'[\s()]', '', context._text(self.src, a)) if a is not None and a.extent.end.offset - a.extent.start.offset < 80 else ''
                            if t.isidentifier():
                                self.passed[c.spelling, i] = t
                elif k == K.DECL_REF_EXPR:
                    r = c.referenced
                    if r is None:
                        continue
                    if r.kind == K.FUNCTION_DECL:
                        self.funcs.add(r.spelling)
                        if c.extent.start.offset not in callee:
                            self.taken.add(r.spelling)
                    elif r.kind == K.VAR_DECL:
                        parent = r.semantic_parent
                        if parent is not None and parent.kind == K.FUNCTION_DECL:
                            if r.storage_class != StorageClass.STATIC:      # also `register ... asm("rsp")`
                                continue
                            name = parent.spelling + '.' + r.spelling
                        else:
                            name = r.spelling
                            r = self.decls.get(name, r)
                        if name in self.vars:
                            continue
                        self.vars[name] = r
                    else:
                        continue
                    d = r.get_definition()
                    if d is not None and d.extent.start.offset not in seen:
                        seen.add(d.extent.start.offset); todo.append(d)
            # The tree has no children for the operands of inline assembly (this_cpu_ptr(&x), static keys): there the text decides.
            if fname and b'asm' in (body := self.src[cur.extent.start.offset:cur.extent.end.offset]):
                words = {w.decode() for w in re.findall(rb'[A-Za-z_]\w*', re.sub(rb'"(?:[^"\\\n]|\\.)*"', b'', body))}
                self.fields |= {w.decode() for w in re.findall(rb'(?:->|\.)\s*([A-Za-z_]\w*)', body)}
                for w in sorted(words & self.decls.keys()):
                    d = self.decls[w]
                    if d.kind == K.VAR_DECL:
                        if w in self.vars or d.storage_class == StorageClass.REGISTER:
                            continue
                        self.vars[w] = d
                    elif w == fname or not d.is_definition():
                        continue
                    else:
                        self.funcs.add(w)
                    if (mine(d) if d.kind == K.VAR_DECL else True) and d.extent.start.offset not in seen:
                        seen.add(d.extent.start.offset); todo.append(d)
        self.own = {n for n, d in self.decls.items() if mine(d)}
        for (what, name), t in list(self.casts.items()):      # dev_get_drvdata(dev) is dev->driver_data
            for _ in range(4):
                if what == 'CALL' and name in self.gives:
                    what, name = self.gives[name]
                    self.casts.setdefault((what, name), t)

    MEMBER = re.compile(r'\(\s*\(\s*void\s*\*\s*\)\s*\(+\s*(\w+)\s*\)+\s*-\s*__builtin_offsetof\s*\(.*?,\s*([\w.]+)\s*\)\s*\)$', re.S)

    # list_first_entry(&x->head, ...): the same around `(&x->head)->next`
    HEAD = re.compile(r'\(\s*\(\s*void\s*\*\s*\)\s*\(+\s*&?\s*\(*(?:[\w.>()\[\]-]*?(?:->|\.))?(\w+)\s*\)*\s*->\s*(?:next|prev|first)\s*\)+\s*-\s*__builtin_offsetof\s*\(.*?,\s*([\w.]+)\s*\)\s*\)$', re.S)

    def container(self, c, cur, fname):
        """container_of(ptr, type, member), as the macro leaves it: (type *)((void *)(ptr) - __builtin_offsetof(type, member))"""
        text = context._text(self.src, c) if c.extent.end.offset - c.extent.start.offset < 600 else ''
        m, t = self.MEMBER.search(text) or self.HEAD.search(text), c.type.get_canonical()
        if not m or t.kind != T.POINTER or t.get_pointee().get_canonical().kind != T.RECORD:
            return
        whole, bits = t.get_pointee(), 0
        at = whole.get_canonical()
        for part in m.group(2).split('.'):
            off = at.get_offset(part)
            if off < 0:
                return
            bits += off
            f = next((x for x in at.get_fields() if x.spelling == part), None)
            at = f.type.get_canonical() if f is not None else at
        if m.re is self.HEAD:
            self.entries.setdefault(m.group(1), (whole, bits // 8))
        else:
            self.inside.setdefault((fname, m.group(1)), (whole, m.group(2), bits // 8))

    def whole(self, name):
        """(type, member, byte) if parameter `name` of the target points at a member of something larger."""
        own = self.inside.get((self.target.spelling, name))
        if own:
            return own
        for (fn, i), p in self.passed.items():
            d = self.decls.get(fn)
            if p == name and d is not None:
                ps = [a.spelling for a in d.get_arguments()]
                if i < len(ps) and (fn, ps[i]) in self.inside:
                    return self.inside[fn, ps[i]]
        return None

    @staticmethod
    def bare(c):
        """The expression below c without the parentheses and implicit conversions around it."""
        for _ in range(5):
            c = next((x for x in c.get_children() if x.kind.is_expression()), None)
            if c is None or c.kind not in (K.UNEXPOSED_EXPR, K.PAREN_EXPR):
                break
        return c

    def cast(self, c, own):
        t = c.type.get_canonical()
        if t.kind != T.POINTER or t.get_pointee().get_canonical().kind != T.RECORD or t.get_pointee().get_canonical().get_size() <= 0:
            return
        kid = self.bare(c)
        if kid is None:
            return
        k = kid.type.get_canonical()
        if k.kind != T.POINTER or k.get_pointee().get_canonical().kind != T.VOID:
            return
        what = 'FIELD' if kid.kind == K.MEMBER_REF_EXPR else 'CALL' if kid.kind == K.CALL_EXPR else 'PARM' if own and kid.kind == K.DECL_REF_EXPR and kid.referenced is not None and kid.referenced.kind == K.PARM_DECL else None
        if what and kid.spelling:
            self.casts.setdefault((what, kid.spelling), t.get_pointee())

    def static(self, name):
        return '.' in name or self.decls[name].storage_class == StorageClass.STATIC

    def constant(self, name):
        t = self.vars[name].type if name in self.vars else self.decls[name].type
        while not (t.is_const_qualified() or t.get_canonical().is_const_qualified()):      # for an array clang keeps `const` in one of the two
            if t.get_canonical().kind not in (T.CONSTANTARRAY, T.INCOMPLETEARRAY):
                return False
            t = t.element_type if t.kind in (T.CONSTANTARRAY, T.INCOMPLETEARRAY) else t.get_canonical().element_type
        return True


# ---- objects ------------------------------------------------------------------
def by_value(t):
    """(bits, signed) of an argument or result passed in one integer register, also for a small struct such as kuid_t."""
    s = census.scalar(t)
    if s:
        return s
    c = t.get_canonical()
    if c.kind == T.RECORD and c.get_size() in (1, 2, 4, 8) and 'float' not in c.spelling and 'double' not in c.spelling:
        return (c.get_size() * 8, False)
    return None


def pair(t):
    """A struct of 9 to 16 bytes (struct timespec64): passed and returned in two registers, as the kernel has no floating point."""
    c = t.get_canonical()
    return c.kind == T.RECORD and 8 < c.get_size() <= 16 and c.get_align() <= 8


class Graph:
    """Builds the objects. A pointer field gets an object of its own only if the code names the field."""

    def __init__(self, reach, deep=False):
        self.reach, self.used, self.deep, self.naming = reach, reach.fields, deep, None
        self.nodes, self.fns, self.total = [], [], 0

    def has_used(self, t, depth=0):
        c = t.get_canonical()
        while c.kind == T.CONSTANTARRAY:
            c = c.element_type.get_canonical()
        if c.kind != T.RECORD or depth > 8:
            return False
        return any(f.spelling in self.used or self.has_used(f.type, depth + 1) for f in c.get_fields())

    def walk(self, t, base, path, name, out, owners, depth=0):
        c = t.get_canonical()
        size = c.get_size()
        if size <= 0:
            return
        hot = name in self.used
        if len(out) > MAX_LEAVES or depth > 14:
            out.append(dict(kind='raw', off=base // 8, size=size, path=path, hot=False))
            return
        if c.kind == T.RECORD and base % 8 == 0:
            fields = list(c.get_fields())
            if c.get_declaration().kind == K.UNION_DECL and fields:
                # one view of the union: the member the code names, itself or through its own fields
                pick = [f for f in fields if f.spelling in self.used] or [f for f in fields if self.has_used(f.type)] or [max(fields, key=lambda f: f.type.get_size())]
                fields = [max(pick, key=lambda f: f.type.get_canonical().get_size())]
            owners = owners + [(c.spelling, base // 8)]
            for f in fields:
                off = base + f.get_field_offsetof()
                known = f.spelling and '(' not in f.spelling      # an anonymous struct or union adds nothing to a name
                p = (path + '.' if path else '') + f.spelling if known else path
                n = f.spelling if known else name
                if f.is_bitfield():
                    s = census.scalar(f.type)
                    if f.get_bitfield_width():
                        out.append(dict(kind='bits', bit=off, width=f.get_bitfield_width(), signed=bool(s and s[1]), path=p, hot=n in self.used))
                else:
                    self.walk(f.type, off, p, n, out, owners, depth + 1)
            return
        if c.kind == T.CONSTANTARRAY:
            n, e = c.get_array_size(), c.element_type
            es = e.get_canonical().get_size()
            if n <= 0 or es <= 0:
                return
            ptrs = e.get_canonical().kind == T.POINTER
            if census.scalar(e) or n > (8 if ptrs else 16):
                out.append(dict(kind='raw', off=base // 8, size=size, path=path, elem=es if census.scalar(e) else 0, hot=hot and bool(census.scalar(e)), nil=not census.scalar(e)))
                return
            for i in range(n):
                self.walk(e, base + i * es * 8, f'{path}[{i}]', name, out, owners, depth + 1)
            return
        if c.kind == T.POINTER:
            p = c.get_pointee()
            leaf = dict(kind='ptr', off=base // 8, path=path, hot=hot, type=p)
            for n, at in reversed(owners):
                if p.get_canonical().kind == T.RECORD and re.sub(r'\b(const|volatile) ', '', p.get_canonical().spelling) == re.sub(r'\b(const|volatile) ', '', n):
                    leaf['self'] = at
                    break
            out.append(leaf)
            return
        s = census.scalar(t)
        if s:
            out.append(dict(kind='int', off=base // 8, bits=s[0], signed=s[1], bool=c.kind == T.BOOL, path=path, hot=hot))
        else:
            out.append(dict(kind='raw', off=base // 8, size=size, path=path, hot=False))

    def new(self, root=False, **kw):
        if len(self.nodes) >= (MAX_ROOTS if root else MAX_NODES):
            return None
        self.nodes.append(dict(dict(kind='rec', fill=[], hot=[], ptrs=[], const=False), id=len(self.nodes), **kw))
        if self.naming:
            self.nodes[-1]['common'], self.naming = self.naming, None
        self.total += kw['size']
        if self.total > MAX_WORLD:
            raise Unsupported(f'needs more than {MAX_WORLD // 1024} KiB of objects')
        return self.nodes[-1]

    def blob(self, name, size=BLOB, kind='blob', cname='plain data', root=False):
        n = self.new(root, name=name, size=size, kind=kind, cname=cname, tname='u8', fill=[[0, size]])
        if n:
            n['hot'] = [dict(kind='raw', off=0, size=min(size, 64), path='', elem=1)]
        return n

    def object(self, t, name, chain=(), whole=False, root=False):
        """The node for one object of type t (record, scalar, pointer or array), or None when it cannot be made."""
        c = t.get_canonical()
        cname = re.sub(r' at /k/[^)]*', '', c.spelling)
        size = c.get_size()
        if c.kind == T.VOID or c.kind in (T.FUNCTIONPROTO, T.FUNCTIONNOPROTO):
            return self.blob(name, size=1024, root=root) if c.kind == T.VOID else None      # also device registers
        if size <= 0:          # contents not visible here, or an array of unknown length: only its address means something
            return self.new(root, name=name, size=4096 if c.kind == T.INCOMPLETEARRAY else 64, cname=cname, tname='u8', kind='opaque')
        if size > MAX_NODE:
            raise Unsupported(f'object of {size} bytes ({cname})')
        s = census.scalar(t)
        if s and s[0] == 8 and c.kind in (T.CHAR_U, T.CHAR_S) and not whole:
            return self.blob(name, kind='str', cname='C string', root=root)
        if s and not whole:
            return self.blob(name, cname=f'{t.spelling} values', root=root)
        node = self.new(root, name=name, size=size, cname=cname, tname=layout._name(c) or 'u8')
        if node is None:
            return None
        leaves = []
        self.walk(t, 0, '', '', leaves, [])
        if c.kind != T.RECORD:
            for l in leaves:
                l['hot'] = not l.get('nil')          # a plain variable: naming it is using it
                l['path'] = l['path'] or 'value'
        chain = (*chain, (cname, node['id']))
        node['fill'] = layout._ranges([l for l in leaves if not l.get('nil')], size)
        for l in leaves:
            if l['kind'] == 'ptr':
                self.entry(l, node, name, chain)
                p = self.pointer(l, node, chain)
                if p:
                    node['ptrs'].append(p)
            elif cname.endswith('struct pt_regs') and l['path'] in getattr(self.reach, 'user', {}) and len(chain) < MAX_DEPTH:
                kid = self.object(self.reach.user[l['path']], f"{name}.{l['path']}", chain)
                if kid:
                    node['ptrs'].append(dict(off=l['off'], path=l['path'], to='node', ref=kid['id'], choice=True))
            elif l['hot'] and len(node['hot']) < MAX_HOT:
                h = {k: l[k] for k in ('kind', 'off', 'bits', 'signed', 'bool', 'bit', 'width', 'size', 'elem', 'path') if k in l}
                if h['kind'] == 'raw':
                    h['full'], h['size'] = h['size'], min(h['size'], 64)
                node['hot'].append(h)
        return node

    def entry(self, l, node, name, chain):
        """A list head whose entries the code looks at gets one or two of them (or none: the input chooses)."""
        parts = l['path'].split('.')
        if parts[-1] != 'next' or 'self' not in l or l['self'] != l['off'] or len(chain) >= MAX_DEPTH:
            return
        head = parts[-2] if len(parts) > 1 else name.split('.')[-1]
        known = self.reach.entries.get(re.sub(r'\[\d+\]$', '', head))
        if not known or any(re.sub(r'\b(const|volatile) ', '', known[0].get_canonical().spelling) == re.sub(r'\b(const|volatile) ', '', n) for n, _ in chain):
            return
        refs = [self.object(known[0], f"{node['name']}.{'.'.join(parts[:-1]) or 'list'}[{k}]".replace('..', '.'), chain) for k in range(2)]
        refs = [r['id'] for r in refs if r]
        if refs:
            node.setdefault('lists', []).append(dict(off=l['off'], at=known[1], refs=refs))

    def pointer(self, l, node, chain):
        """What this pointer field holds on entry. None: NULL, and no input ever says otherwise."""
        p, d = l['type'], dict(off=l['off'], path=l['path'])
        if p.get_canonical().kind == T.VOID:
            p = self.reach.casts.get(('FIELD', l['path'].rsplit('.', 1)[-1]), p)
        c = p.get_canonical()
        if 'self' in l and l['path'].rsplit('.', 1)[-1] in ('next', 'prev') and 'list_head' in c.spelling:
            return dict(d, to='self', at=l['self'], choice=False)       # an empty list
        if not l['hot']:
            return None
        if 'self' in l:       # the next of a chain, a branch of a tree: one more of its kind, or the end
            again = sum(re.sub(r'\b(const|volatile) ', '', n) == re.sub(r'\b(const|volatile) ', '', c.spelling) for n, _ in chain)
            kid = self.object(p, f"{node['name']}.{l['path']}", chain) if again < 2 and len(chain) < MAX_DEPTH else None
            return dict(d, to='node', ref=kid['id'], choice=True, chain=True) if kid else None
        if c.kind in (T.FUNCTIONPROTO, T.FUNCTIONNOPROTO):
            i = self.function(c, f"{node['name']}.{l['path']}")
            return dict(d, to='fn', ref=i, choice=True) if i is not None else None
        want = re.sub(r' at /k/[^)]*', '', c.spelling)
        bare = lambda s: re.sub(r'\b(const|volatile) ', '', s)
        for cname, i in chain:           # child->parent, task->group_leader: back to the object that led here
            if bare(cname) == bare(want):
                return dict(d, to='node', ref=i, choice=True)
        kid = self.object(p, f"{node['name']}.{l['path']}", chain) if len(chain) < MAX_DEPTH else None
        kid = kid or self.common(p, want)
        return dict(d, to='node', ref=kid['id'], choice=True) if kid else None

    def common(self, t, cname):
        """Deep worlds only: beyond the depth limit every pointer to one type leads to the same object of that type, so code that
        follows a long way (file->inode->sb->ops) finds something there. Without it such a pointer is always NULL."""
        if not self.deep or not 0 < t.get_canonical().get_size() <= 65536 and t.get_canonical().kind != T.VOID:
            return None
        plain = re.sub(r'\b(const|volatile) ', '', cname)
        for n in self.nodes:
            if n.get('common') == plain:
                return n
        if self.total > MAX_WORLD // 2:
            return None
        self.naming = plain
        return self.object(t, 'any ' + plain, tuple(('', -1) for _ in range(MAX_DEPTH)), root=True)

    def look(self, t):
        """[byte, size] of the plain fields to write down when a call is given the address of a local variable of type t: the
        ones the code names. Memory the harness made is compared anyway; a local is only visible here."""
        c = t.get_canonical()
        s = census.scalar(t)
        if s:
            return [[0, s[0] // 8]]
        if c.kind != T.RECORD or not 0 < c.get_size() <= 4096:
            return []
        leaves = []
        self.walk(t, 0, '', '', leaves, [])
        return [[l['off'], l['bits'] // 8] for l in leaves if l['kind'] == 'int' and l['hot']][:24]

    def function(self, c, label):
        """A function pointer: the driver has a recording function of exactly that type."""
        sig = signature(c, self)
        if isinstance(sig, str) or len(self.fns) >= 60:
            return None
        self.fns.append(dict(sig, name=label, ret=self.result(c.get_result(), label)))
        return len(self.fns) - 1

    def result(self, t, label):
        """How a stub answers: nothing, a number, or an object of its own (one of two, so that two calls give two objects)."""
        c = t.get_canonical()
        if c.kind == T.VOID:
            return dict(kind='void')
        s = by_value(t)
        if s:
            return dict(kind='int', bits=s[0], signed=s[1], bool=c.kind == T.BOOL)
        if pair(t):
            return dict(kind='pair', c=t.spelling)
        if c.kind != T.POINTER:
            raise Unsupported(f'{label} returns {t.spelling}')
        p = c.get_pointee()
        name = label + '()'
        if p.get_canonical().kind == T.VOID:
            p = self.reach.casts.get(('CALL', label), p)
        node = self.blob(name, size=512, root=True) if p.get_canonical().kind == T.VOID else self.object(p, name, root=True)
        if node is None:
            return dict(kind='ptr', refs=[], bits=64)
        twin = self.new(True, **{**{k: v for k, v in node.items() if k != 'id'}, 'name': label + '()#2'})
        return dict(kind='ptr', refs=[node['id'], twin['id']] if twin else [node['id']])


def signature(ftype, graph):
    """Arguments of a function type as the stub sees them, or a string saying why not."""
    c = ftype.get_canonical()
    args = []
    if c.kind == T.FUNCTIONPROTO:
        for i, a in enumerate(c.argument_types()):
            s = by_value(a)
            if s:
                args.append(dict(kind='int', bits=s[0], signed=s[1], bool=a.get_canonical().kind == T.BOOL, c=a.spelling))
            elif a.get_canonical().kind == T.POINTER:
                p = a.get_canonical().get_pointee()
                args.append(dict(kind='ptr', **({'empty': True} if p.get_canonical().kind == T.RECORD and p.get_canonical().get_size() == 0 else {}), text=p.get_canonical().kind in (T.CHAR_U, T.CHAR_S) and p.is_const_qualified(), look=graph.look(p), c=a.spelling))
            else:
                return 'argument ' + a.spelling
    return dict(args=args, variadic=c.kind == T.FUNCTIONPROTO and c.is_function_variadic())


# ---- the contract ---------------------------------------------------------------
REGS = ('di', 'si', 'dx', 'r10', 'r8', 'r9')


def syscall(rec, reach):
    """{argument number: what it points to} for the wrappers of a system call. They take every argument as a plain number
    (__se_sys_x) or as a saved register (__x64_sys_x); only __do_sys_x says which of them are addresses."""
    m = re.match(r'__(?:se|x64)_(sys_\w+)$', rec['name'])
    d = m and reach.decls.get('__do_' + m.group(1))
    if not d:
        return {}
    return {i: a.type.get_canonical().get_pointee() for i, a in enumerate(d.get_arguments()) if i < 6 and a.type.get_canonical().kind == T.POINTER}


def normal(rec, reach):
    """The record with small structs passed by value written as the integers they are in the ABI."""
    if rec.get('variadic') or rec.get('va'):
        raise Unsupported('signature: variadic')
    ps = []
    reach.user, real = {}, syscall(rec, reach)
    for i, (p, a) in enumerate(zip(rec['params'], reach.target.get_arguments())):
        if i in real and rec['name'].startswith('__se_'):
            reach.user[i] = real[i]
            ps.append(dict(p, src=i, kind='ptr', to='void' if real[i].get_canonical().kind == T.VOID else 'record', const=False))
            continue
        if p['kind'] == 'other' and a.type.get_canonical().kind in (T.CONSTANTARRAY, T.INCOMPLETEARRAY, T.VARIABLEARRAY):
            ps.append(dict(p, src=i, kind='ptr', to='array', const=a.type.get_canonical().element_type.is_const_qualified()))      # `u32 out[8]` is a pointer
            continue
        if p['kind'] == 'other':
            s = by_value(a.type)
            if not s and pair(a.type) and len(rec['params']) <= 5 and not any(q.get('half') for q in ps):      # two registers
                ps += [dict(p, name=f"{p['name']}_{k}", kind='int', bits=64, signed=False, byvalue=p['c'], half=k, src=i) for k in ('lo', 'hi')]
                continue
            if not s:
                raise Unsupported(f"signature: parameter {p['name']}: {p['c']} by value")
            p = dict(p, kind='int', bits=s[0], signed=s[1], byvalue=p['c'])
        ps.append(dict(p, src=i))
    if rec['name'].startswith('__x64_'):
        reach.user = {REGS[i]: t for i, t in real.items()}
    ret = rec['ret']
    if ret['kind'] == 'other':
        s = by_value(reach.target.result_type)
        if not s:
            raise Unsupported('signature: returns ' + ret['c'])
        ret = dict(ret, kind='int', bits=s[0], signed=s[1], byvalue=ret['c'])
    return dict(rec, params=ps, ret=ret)


def candidates(rec, reach, undefined, present, deep=False):
    """Contracts to try. `undefined`: symbols the unit asks others for. `present`: symbols its object has."""
    rec = normal(rec, reach)
    g = Graph(reach, deep)
    ptrs = {i for i, p in enumerate(rec['params']) if p['kind'] == 'ptr' and p.get('to') != 'int'}
    base = contracts._candidates(dict(rec, params=[dict(p, to='void', const=False) if i in ptrs else p for i, p in enumerate(rec['params'])]))[0]
    args = list(reach.target.get_arguments())
    ps = []
    for i, (p, b) in enumerate(zip(rec['params'], base['params'])):
        if i not in ptrs or (p.get('to') == 'void' and 'by' in (b.get('len') if isinstance(b.get('len'), dict) else {})):
            ps.append(dict(b, byvalue=p['byvalue'], **({'half': p['half']} if 'half' in p else {})) if p.get('byvalue') else b)
            continue
        at = p['src']
        t = args[at].type.get_canonical() if at not in reach.user else reach.user[at]
        t = t if at in reach.user else t.get_pointee() if t.kind == T.POINTER else t if t.kind == T.CONSTANTARRAY else t.element_type
        big = reach.whole(p['name'])
        if big:
            node = g.object(big[0], p['name'], root=True)
            if node is None:
                raise Unsupported(f"signature: parameter {p['name']}: {p['c']}")
            ps.append(dict(name=p['name'], role='node', node=node['id'], at=big[2], member=big[1], const=bool(p.get('const')), tname='u8', cname=node['cname']))
            continue
        real = reach.casts.get(('PARM', p['name'])) if p.get('to') == 'void' else None
        if real is not None:
            t, p = real, dict(p, to='record')
        if p.get('to') == 'fn':
            f = g.function(t.get_canonical(), p['name'])
            if f is None:
                raise Unsupported(f"signature: parameter {p['name']}: {p['c']}")
            ps.append(dict(name=p['name'], role='fn', fn=f, ctype=p['c']))
            continue
        node = g.object(t, p['name'], whole=p.get('to') in ('ptr', 'array'), root=True) if p.get('to') != 'void' else g.blob(p['name'], 1024, root=True)
        if node is None:
            raise Unsupported(f"signature: parameter {p['name']}: {p['c']}")
        if deep and node['kind'] == 'rec' and node['size'] <= 512 and 'common' not in node:      # perhaps a table: three more, zero but for the fill
            one, node['row'] = node['size'], 4
            node['size'] *= 4
            node['fill'] = [[at + k * one, n] for k in range(4) for at, n in node['fill']]
        ps.append(dict(name=p['name'], role='node', node=node['id'], const=bool(p.get('const')), tname=node['tname'], cname=node['cname']))
    globs, consts, stubs, asm = [], [], [], []
    if rec['name'] in undefined:
        # `extern inline` with gnu_inline (native_save_fl): the compiler emits no body, so "the C original" would be a stub that
        # writes down a call to the function itself and answers from the tape. No translation can equal that (A-OR1).
        raise Unsupported(f"the C has no body of its own here: {rec['name']} is extern inline, its unit emits none, and the test would compare against a recorded call to itself")
    # one function may hold several statics of one name (each use of a macro makes one): clang numbers them
    for n in [n for n in reach.vars if '.' in n]:
        reach.vars.update({q: reach.vars[n] for q in present if q.startswith(n + '.') and q[len(n) + 1:].isdigit()})
    state = [n for n in reach.vars if (n in reach.own or '.' in n) and reach.vars[n].storage_class != StorageClass.REGISTER]
    for n in sorted({*state, *(u for u in undefined if u in reach.decls and reach.decls[u].kind == K.VAR_DECL)}):
        d = reach.vars.get(n) or reach.decls[n]
        outside = n in undefined
        if not outside and n not in present:
            continue            # the compiler needed no storage for it
        t = d.type
        call = re.search(r'\bstatic_call', t.get_canonical().spelling)
        if reach.constant(n) and not outside:
            consts.append(dict(sym=n, size=max(1, t.get_size())))
            continue
        if t.get_canonical().get_size() == 0:
            continue
        node = g.object(t, n, whole=True, root=True)
        if node is None or len(globs) >= MAX_STATE:
            raise Unsupported('reaches too much kernel state')
        node.update(sym=n, const=reach.constant(n))
        globs.append(dict(sym=n, node=node['id'], define=outside, ctype=re.sub(r' at /k/[^)]*', '', t.spelling), quiet=bool(call) or 'ratelimit_state' in t.spelling, local='.' in n))
    for u in undefined:
        if u in ASM or u in THUNK:
            asm.append(u); continue
        d = reach.decls.get(u)
        if d is None:
            raise Unsupported('needs ' + u + ' (not declared in its unit)')
        if d.kind == K.VAR_DECL:
            continue
        if 'noreturn' in context._text(reach.src, d)[:400].lower():
            stubs.append(dict(name=u, stops=True, args=[], ret=dict(kind='void'))); continue
        sig = signature(d.type, g)
        if isinstance(sig, str):
            raise Unsupported(f'calls {u}: {sig}')
        quiet = bool(QUIET.match(u))
        ret = g.result(d.result_type, u) if not quiet else dict(kind='int', bits=64, signed=True) if d.result_type.get_canonical().kind != T.VOID else dict(kind='void')
        stubs.append(dict(sig, name=u, quiet=quiet, ret=ret))
    if len(stubs) > MAX_STUBS:
        raise Unsupported(f'calls {len(stubs)} functions of other files')
    taken = sorted(n for n in reach.taken if n in reach.own and n in present and n != rec['name'])
    world = dict(version=VERSION, nodes=g.nodes, fns=g.fns, globals=globs, consts=consts + [dict(sym=n, size=1, fn=True) for n in taken], stubs=stubs, asm=asm,
                 errptr=bool({'IS_ERR', 'IS_ERR_OR_NULL', 'PTR_ERR'} & reach.funcs))
    c = dict(base, params=ps, ret=base['ret'], inputs=contracts.INPUTS, world=world)
    if rec['ret'].get('byvalue'):
        c['ret_byvalue'] = rec['ret']['byvalue']
    if deep:
        return [dict(c, variant='world+deep', mood='wild'), dict(c, variant='world+deep+calm', mood='calm'), dict(c, variant='world+deep+linked', mood='linked'), dict(c, variant='world+deep+small', mood='small')]
    return [dict(c, variant='world', mood='wild'), dict(c, variant='world+calm', mood='calm'), dict(c, variant='world+linked', mood='linked'), dict(c, variant='world+small', mood='small')]


LEAD, ROOM, SPARE = 2048, 4096, 240_000


def roomy(c):
    """The contract with spare bytes before and behind every object the test makes itself (A-WORLD2, 0.6.6): zero in
    six of ten inputs, every byte its own value in the others (with the object's fill byte, worlddrv.py).
    For functions that reach outside what the contract thinks an object is: a structure followed by its array, a link
    whose containing structure lies before it, one entry where a table is expected. The spare bytes belong to the
    object's buffer: what is written there is compared like any other byte. All of it together stays under SPARE bytes
    for one input, so with many objects each gets less."""
    from . import contract as contracts
    nodes = c['world']['nodes']
    mine = [n for n in nodes if not n.get('sym') and n['kind'] != 'str']
    # 0.7.0: a pointer to a number taken for one object gets more elements too (contract.longer): it is no object of the
    # world, so it had no spare bytes, and `u64 *table` filled from index 7 had no input under any contract.
    long = contracts.longer([c])
    if long:
        c = dict(long[0], variant=c['variant'])
    if not mine:
        return dict(c, variant=c['variant'].replace('world', 'world+room', 1)) if long else None
    lead = max(64, min(LEAD, SPARE // (3 * len(mine)) // 8 * 8))
    return dict(c, variant=c['variant'].replace('world', 'world+room', 1),
                world=dict(c['world'], nodes=[dict(n, lead=lead, room=2 * lead) if not n.get('sym') and n['kind'] != 'str' else n for n in nodes]))


def exposed(reach):
    """C text that keeps every variable and address-taken function of the unit from being folded away, and the names of
    those that are private to the file."""
    keep = sorted({n for n in reach.vars if '.' not in n and n in reach.own and reach.vars[n].storage_class != StorageClass.REGISTER} | {n for n in reach.taken if n in reach.own})
    tail = ''.join(f'\nconst void *const {VAR}{n} __attribute__((used)) = (const void *)(__typeof_unqual__({n}) *)&{n};' if reach.decls[n].kind == K.VAR_DECL
                   else f'\n__typeof__({n}) *const {VAR}{n} __attribute__((used)) = {n};' for n in keep)
    names = {n for n in reach.vars if ('.' in n or n in reach.own) and reach.static(n)} | {n for n in keep if reach.static(n)}
    return tail, sorted(names | {n + '.*' for n in names if '.' in n})
