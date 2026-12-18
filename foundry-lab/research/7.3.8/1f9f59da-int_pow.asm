$ objdump -drw -Mintel --disassemble=int_pow ../kf-turn2/receipts/r1l5-1.o.bin

../kf-turn2/receipts/r1l5-1.o.bin:     file format elf64-x86-64


Disassembly of section .text.int_pow:

0000000000000000 <int_pow>:
   0:	85 f6                	test   esi,esi
   2:	74 26                	je     2a <int_pow+0x2a>
   4:	b9 01 00 00 00       	mov    ecx,0x1
   9:	b8 01 00 00 00       	mov    eax,0x1
   e:	66 90                	xchg   ax,ax
  10:	40 f6 c6 01          	test   sil,0x1
  14:	48 89 fa             	mov    rdx,rdi
  17:	48 0f 44 d1          	cmove  rdx,rcx
  1b:	48 0f af c2          	imul   rax,rdx
  1f:	d1 ee                	shr    esi,1
  21:	48 0f af ff          	imul   rdi,rdi
  25:	85 f6                	test   esi,esi
  27:	75 e7                	jne    10 <int_pow+0x10>
  29:	c3                   	ret
  2a:	b8 01 00 00 00       	mov    eax,0x1
  2f:	c3                   	ret

Disassembly of section .text.int_sqrt:

Disassembly of section .text.num_digits:
