$ objdump -drw -Mintel --disassemble=int_sqrt ../kf-turn2/receipts/r2l7-1.o.bin

../kf-turn2/receipts/r2l7-1.o.bin:     file format elf64-x86-64


Disassembly of section .text.int_pow:

Disassembly of section .text.int_sqrt:

0000000000000000 <int_sqrt>:
   0:	53                   	push   rbx
   1:	48 89 fb             	mov    rbx,rdi
   4:	48 89 f8             	mov    rax,rdi
   7:	48 c1 e8 20          	shr    rax,0x20
   b:	75 27                	jne    34 <int_sqrt+0x34>
   d:	48 81 fb 00 00 01 00 	cmp    rbx,0x10000
  14:	0f 83 06 01 00 00    	jae    120 <int_sqrt+0x120>
  1a:	48 81 fb 00 01 00 00 	cmp    rbx,0x100
  21:	0f 83 c4 01 00 00    	jae    1eb <int_sqrt+0x1eb>
  27:	0f b6 bc 1b 00 00 00 00 	movzx  edi,BYTE PTR [rbx+rbx*1+0x0]	2b: R_X86_64_32S	.rodata..Lanon.43753574ceb23d3d437834b6acb29856.0
  2f:	48 89 f8             	mov    rax,rdi
  32:	5b                   	pop    rbx
  33:	c3                   	ret
  34:	48 0f bd f3          	bsr    rsi,rbx
  38:	48 83 f6 3f          	xor    rsi,0x3f
  3c:	89 f1                	mov    ecx,esi
  3e:	80 e1 3e             	and    cl,0x3e
  41:	48 d3 e3             	shl    rbx,cl
  44:	48 89 d8             	mov    rax,rbx
  47:	48 c1 e8 38          	shr    rax,0x38
  4b:	01 c0                	add    eax,eax
  4d:	0f b6 b8 00 00 00 00 	movzx  edi,BYTE PTR [rax+0x0]	50: R_X86_64_32S	.rodata..Lanon.43753574ceb23d3d437834b6acb29856.0
  54:	89 f9                	mov    ecx,edi
  56:	01 f9                	add    ecx,edi
  58:	0f b6 90 00 00 00 00 	movzx  edx,BYTE PTR [rax+0x0]	5b: R_X86_64_32S	.rodata..Lanon.43753574ceb23d3d437834b6acb29856.0+0x1
  5f:	c1 e2 04             	shl    edx,0x4
  62:	48 89 d8             	mov    rax,rbx
  65:	48 c1 e8 34          	shr    rax,0x34
  69:	83 e0 0f             	and    eax,0xf
  6c:	09 d0                	or     eax,edx
  6e:	31 d2                	xor    edx,edx
  70:	66 f7 f1             	div    cx
  73:	49 89 d8             	mov    r8,rbx
  76:	49 c1 e8 30          	shr    r8,0x30
  7a:	31 c9                	xor    ecx,ecx
  7c:	0f b7 d2             	movzx  edx,dx
  7f:	40 c0 e7 04          	shl    dil,0x4
  83:	40 0f b6 ff          	movzx  edi,dil
  87:	01 c7                	add    edi,eax
  89:	0f b7 ff             	movzx  edi,di
  8c:	c1 e2 04             	shl    edx,0x4
  8f:	41 83 e0 0f          	and    r8d,0xf
  93:	41 09 d0             	or     r8d,edx
  96:	0f af c0             	imul   eax,eax
  99:	66 41 29 c0          	sub    r8w,ax
  9d:	8d 44 3f ff          	lea    eax,[rdi+rdi*1-0x1]
  a1:	0f 43 c1             	cmovae eax,ecx
  a4:	66 83 df 00          	sbb    di,0x0
  a8:	44 01 c0             	add    eax,r8d
  ab:	44 0f b7 c7          	movzx  r8d,di
  af:	45 01 c0             	add    r8d,r8d
  b2:	0f b7 d0             	movzx  edx,ax
  b5:	c1 e2 08             	shl    edx,0x8
  b8:	48 89 d8             	mov    rax,rbx
  bb:	48 c1 e8 28          	shr    rax,0x28
  bf:	0f b6 c0             	movzx  eax,al
  c2:	09 d0                	or     eax,edx
  c4:	31 d2                	xor    edx,edx
  c6:	41 f7 f0             	div    r8d
  c9:	49 89 d8             	mov    r8,rbx
  cc:	49 c1 e8 20          	shr    r8,0x20
  d0:	c1 e7 08             	shl    edi,0x8
  d3:	0f b7 ff             	movzx  edi,di
  d6:	01 c7                	add    edi,eax
  d8:	c1 e2 08             	shl    edx,0x8
  db:	45 0f b6 c0          	movzx  r8d,r8b
  df:	41 09 d0             	or     r8d,edx
  e2:	0f af c0             	imul   eax,eax
  e5:	41 29 c0             	sub    r8d,eax
  e8:	8d 44 3f ff          	lea    eax,[rdi+rdi*1-0x1]
  ec:	0f 43 c1             	cmovae eax,ecx
  ef:	41 8d 14 00          	lea    edx,[r8+rax*1]
  f3:	83 df 00             	sbb    edi,0x0
  f6:	48 8d 0c 3f          	lea    rcx,[rdi+rdi*1]
  fa:	48 c1 e2 10          	shl    rdx,0x10
  fe:	89 d8                	mov    eax,ebx
 100:	c1 e8 10             	shr    eax,0x10
 103:	48 09 d0             	or     rax,rdx
 106:	48 09 ca             	or     rdx,rcx
 109:	48 c1 ea 20          	shr    rdx,0x20
 10d:	66 85 d2             	test   dx,dx
 110:	0f 84 a8 00 00 00    	je     1be <int_sqrt+0x1be>
 116:	31 d2                	xor    edx,edx
 118:	48 f7 f1             	div    rcx
 11b:	e9 a2 00 00 00       	jmp    1c2 <int_sqrt+0x1c2>
 120:	0f bd f3             	bsr    esi,ebx
 123:	83 f6 1f             	xor    esi,0x1f
 126:	89 f1                	mov    ecx,esi
 128:	80 e1 1e             	and    cl,0x1e
 12b:	d3 e3                	shl    ebx,cl
 12d:	89 d8                	mov    eax,ebx
 12f:	c1 e8 18             	shr    eax,0x18
 132:	0f b6 8c 00 00 00 00 00 	movzx  ecx,BYTE PTR [rax+rax*1+0x0]	136: R_X86_64_32S	.rodata..Lanon.43753574ceb23d3d437834b6acb29856.0
 13a:	89 cf                	mov    edi,ecx
 13c:	01 cf                	add    edi,ecx
 13e:	0f b6 94 00 00 00 00 00 	movzx  edx,BYTE PTR [rax+rax*1+0x0]	142: R_X86_64_32S	.rodata..Lanon.43753574ceb23d3d437834b6acb29856.0+0x1
 146:	c1 e2 04             	shl    edx,0x4
 149:	89 d8                	mov    eax,ebx
 14b:	c1 e8 14             	shr    eax,0x14
 14e:	83 e0 0f             	and    eax,0xf
 151:	09 d0                	or     eax,edx
 153:	31 d2                	xor    edx,edx
 155:	66 f7 f7             	div    di
 158:	89 df                	mov    edi,ebx
 15a:	c1 ef 10             	shr    edi,0x10
 15d:	45 31 c0             	xor    r8d,r8d
 160:	0f b7 d2             	movzx  edx,dx
 163:	c0 e1 04             	shl    cl,0x4
 166:	0f b6 c9             	movzx  ecx,cl
 169:	01 c1                	add    ecx,eax
 16b:	0f b7 c9             	movzx  ecx,cx
 16e:	c1 e2 04             	shl    edx,0x4
 171:	83 e7 0f             	and    edi,0xf
 174:	09 d7                	or     edi,edx
 176:	0f af c0             	imul   eax,eax
 179:	66 29 c7             	sub    di,ax
 17c:	8d 44 09 ff          	lea    eax,[rcx+rcx*1-0x1]
 180:	41 0f 43 c0          	cmovae eax,r8d
 184:	66 83 d9 00          	sbb    cx,0x0
 188:	01 f8                	add    eax,edi
 18a:	0f b7 f9             	movzx  edi,cx
 18d:	01 ff                	add    edi,edi
 18f:	0f b7 d0             	movzx  edx,ax
 192:	c1 e2 08             	shl    edx,0x8
 195:	0f b6 c7             	movzx  eax,bh
 198:	09 d0                	or     eax,edx
 19a:	31 d2                	xor    edx,edx
 19c:	f7 f7                	div    edi
 19e:	c1 e1 08             	shl    ecx,0x8
 1a1:	0f b7 f9             	movzx  edi,cx
 1a4:	01 c7                	add    edi,eax
 1a6:	89 f8                	mov    eax,edi
 1a8:	f7 e7                	mul    edi
 1aa:	0f 90 c1             	seto   cl
 1ad:	39 d8                	cmp    eax,ebx
 1af:	0f 97 c0             	seta   al
 1b2:	08 c8                	or     al,cl
 1b4:	0f b6 c0             	movzx  eax,al
 1b7:	29 c7                	sub    edi,eax
 1b9:	e9 89 00 00 00       	jmp    247 <int_sqrt+0x247>
 1be:	31 d2                	xor    edx,edx
 1c0:	f7 f1                	div    ecx
 1c2:	c1 e7 10             	shl    edi,0x10
 1c5:	48 01 c7             	add    rdi,rax
 1c8:	48 89 f8             	mov    rax,rdi
 1cb:	48 f7 e7             	mul    rdi
 1ce:	0f 90 c1             	seto   cl
 1d1:	48 39 d8             	cmp    rax,rbx
 1d4:	0f 97 c0             	seta   al
 1d7:	08 c8                	or     al,cl
 1d9:	0f b6 c0             	movzx  eax,al
 1dc:	48 29 c7             	sub    rdi,rax
 1df:	d1 ee                	shr    esi,1
 1e1:	89 f1                	mov    ecx,esi
 1e3:	48 d3 ef             	shr    rdi,cl
 1e6:	48 89 f8             	mov    rax,rdi
 1e9:	5b                   	pop    rbx
 1ea:	c3                   	ret
 1eb:	66 0f bd f3          	bsr    si,bx
 1ef:	83 f6 0f             	xor    esi,0xf
 1f2:	89 f1                	mov    ecx,esi
 1f4:	80 e1 0e             	and    cl,0xe
 1f7:	d3 e3                	shl    ebx,cl
 1f9:	89 df                	mov    edi,ebx
 1fb:	0f b6 c7             	movzx  eax,bh
 1fe:	0f b6 8c 00 00 00 00 00 	movzx  ecx,BYTE PTR [rax+rax*1+0x0]	202: R_X86_64_32S	.rodata..Lanon.43753574ceb23d3d437834b6acb29856.0
 206:	41 89 c8             	mov    r8d,ecx
 209:	41 01 c8             	add    r8d,ecx
 20c:	0f b6 84 00 00 00 00 00 	movzx  eax,BYTE PTR [rax+rax*1+0x0]	210: R_X86_64_32S	.rodata..Lanon.43753574ceb23d3d437834b6acb29856.0+0x1
 214:	c1 e0 04             	shl    eax,0x4
 217:	c1 eb 04             	shr    ebx,0x4
 21a:	83 e3 0f             	and    ebx,0xf
 21d:	09 c3                	or     ebx,eax
 21f:	89 d8                	mov    eax,ebx
 221:	31 d2                	xor    edx,edx
 223:	66 41 f7 f0          	div    r8w
 227:	c0 e1 04             	shl    cl,0x4
 22a:	0f b6 c9             	movzx  ecx,cl
 22d:	01 c1                	add    ecx,eax
 22f:	89 c8                	mov    eax,ecx
 231:	66 f7 e1             	mul    cx
 234:	0f 90 c2             	seto   dl
 237:	66 39 f8             	cmp    ax,di
 23a:	0f 97 c0             	seta   al
 23d:	08 d0                	or     al,dl
 23f:	0f b6 c0             	movzx  eax,al
 242:	29 c1                	sub    ecx,eax
 244:	0f b7 f9             	movzx  edi,cx
 247:	d1 ee                	shr    esi,1
 249:	89 f1                	mov    ecx,esi
 24b:	d3 ef                	shr    edi,cl
 24d:	48 89 f8             	mov    rax,rdi
 250:	5b                   	pop    rbx
 251:	c3                   	ret

Disassembly of section .text.num_digits:
