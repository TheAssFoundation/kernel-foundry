"""Conservative syntax subset for the five diagnostic helper bodies."""
import re
from turn_packet import need

NAMES={'int_pow','int_sqrt','num_digits','crc16','crc7_be','step'}
METHODS=set('wrapping_mul wrapping_add wrapping_sub wrapping_shl wrapping_shr wrapping_abs unsigned_abs max min isqrt ilog10 leading_zeros trailing_zeros count_ones rotate_left rotate_right saturating_add saturating_sub saturating_mul abs_diff checked_ilog10 unwrap_or'.split())
TYPES=r'(?:[iu](?:8|16|32|64|128|size))'
CONTROL={'if','while','in','for','return','else','match'}
BAN=set('f32 f64 unsafe extern static fn macro_rules impl use mod loop trait struct enum async type const include std alloc core union pub crate super self asm dyn continue break move yield await'.split())
TOKEN=re.compile(r'[A-Za-z_]\w*|0[xX][a-fA-F0-9_]+|[0-9][0-9_]*(?:[ui](?:8|16|32|64|128|size))?|::|\.\.=|\.\.|>>=|!=|==|=>|&&|\|\||\S')

def check(body,key):
    need(type(body)==str and 0<len(body.strip())<=3000 and re.fullmatch(r'[a-zA-Z0-9_+\-*/%= &|^~<>(){};.,:\n\t!]+',body),'Unsupported edit text')
    need(not re.search(r'//|/\*|\*/',body),'Comments are not allowed')
    need(not re.search(r'(?<![\w.])\d[\d_]*(?:\.(?!\.)|[Ee][+-]?\d|_?f(?:32|64)\b)',body),
         'Use integer operations only')
    t=TOKEN.findall(body)
    need(not ((BAN|NAMES)&set(t)),'Helper references or unsupported keyword in edit')
    stack=[]
    loops=[]
    for i,x in enumerate(t):
        prev=t[i-1] if i else ''
        if x in ('{','('):stack.append((x,i))
        if x in ('}',')'):
            need(stack and stack[-1][0]==('{' if x=='}' else '('),'Edit escaped function')
            _,opening=stack.pop()
            if x=='}' and loops and opening==loops[-1][0]:
                _,mode=loops.pop()
                if mode=='while':
                    # Only the original bounded, monotonically shrinking u32 exponent.
                    block=t[opening+1:i]
                    need(block[-4:]==['exp','>>=','1',';'] and
                         all(block[j+1:j+2]==['&'] for j,w in enumerate(block[:-4]) if w=='exp'),
                         'End the exponent loop with exp >>= 1 and do not otherwise mutate exp')
        need(len(stack)<30,'Excessive nesting')
        if x=='::':
            need(re.fullmatch(TYPES,prev) and t[i+1:i+2] in (['MIN'],['MAX'],['from']),'Unsupported path')
        if x=='!':
            # A prefix negation is distinct from a macro invocation.
            need(not prev or prev in CONTROL or prev in ('{','(','=','!','&&','||',',',';','=>','&','|','^'),'Unsupported macro or operator')
        if x=='(':
            need(prev not in (')','}'),'Indirect function application')
            if re.match(r'[a-zA-Z_]',prev) and prev not in CONTROL:
                need(i>=2 and ((t[i-2]=='.' and prev in METHODS) or
                                (t[i-2]=='::' and prev=='from')),'Unsupported call '+prev)
        if x in ('while','for'):
            need(not loops,'Nested loops are not allowed')
            if x=='while':
                need(key=='int_pow' and 'exp' not in t[:i] and t[i+1:i+5]==['exp','!=','0','{'] and
                     all(t[j:j+2]!=['&','mut'] for j in range(len(t))),
                     'Only the bounded exponent loop is allowed')
                opening=i+4
            else:
                need(i+6<len(t) and re.fullmatch(r'[A-Za-z_]\w*',t[i+1]) and
                     t[i+2:i+5]==['in','0','..'] and t[i+5].isdigit() and
                     1<=int(t[i+5])<=128 and t[i+6]=='{','Use a literal range 0..N with N from 1 to 128')
                opening=i+6
            loops.append((opening,x))
    need(not stack and not loops,'Unbalanced edit')
