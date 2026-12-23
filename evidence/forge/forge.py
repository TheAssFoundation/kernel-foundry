import re,colorsys,base64,sys
p='assets/index.html';s=open(p).read()
assert 'Foundry Lab</div>' in s and '--ember' not in s
ANVIL='M2 9.2C6 8.6 9 8 12.5 8H30v4h-5c-2.2 0-3.8 1.7-3.8 4v2.6c0 2.3 1.6 3.9 4.6 4.4V27H7.2v-4c3-.5 4.6-2.100 4.6-4.4v-2C8.4 16 4.600 13.600 2 9.2zM5 28.600h22.500V32H5z'.replace('.100','.1').replace('.600','.6').replace('.500','.5')
KEEP={'#2289f5','#a5abb3','#383c42','#15181c'}
FIX={'#8ce9c6':'#ff9a3d','#69d5be':'#ffb561','#ffbb77':'#ffe07a','#0b211b':'#2a1202','#f2f5f4':'#f6f1eb'}
def warm(m):
    h=m.group(0).lower()
    if h in KEEP:return h
    if h in FIX:return FIX[h]
    r,g,b=(int(h[i:i+2],16)/255 for i in (1,3,5))
    H,L,S=colorsys.rgb_to_hls(r,g,b)
    deg=H*360
    if S<0.02 or deg<75 or deg>250:return h
    if S>0.22:H,S=24/360,min(1,S*1.25)      # green accents become ember
    else:H,S=26/360,min(.16,S*1.1+.02)       # cool greys become warm iron
    r,g,b=colorsys.hls_to_rgb(H,L,S)
    return '#%02x%02x%02x'%tuple(round(x*255) for x in (r,g,b))
head,sep,rest=s.partition('<link rel="icon"')
link,sep2,body=rest.partition('>')
body=re.sub(r'#[0-9a-fA-F]{6}\b',warm,body)
mark=f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 48 48"><defs><linearGradient id="h" x1="0" y1="0" x2="0" y2="1"><stop stop-color="#ffd27a"/><stop offset=".55" stop-color="#ff9a3d"/><stop offset="1" stop-color="#e2571c"/></linearGradient></defs><rect x="1" y="1" width="46" height="46" rx="12" fill="#1b1512"/><path fill="url(#h)" transform="translate(7.5 6.5) scale(1.03)" d="{ANVIL}"/></svg>\n'
open('assets/mark.svg','w').write(mark)
s=head+'<link rel="icon" type="image/svg+xml" sizes="any" href="data:image/svg+xml;base64,'+base64.b64encode(mark.encode()).decode()+'">'+body
def sub(a,b,n=1):
    global s
    assert s.count(a)==n,(a[:50],s.count(a)); s=s.replace(a,b)
sub('<title>Foundry Lab</title>','<title>Anvil · Foundry Lab</title>')
sub('<svg viewBox="0 0 32 34" fill="currentColor"><path d="M1 8 16 0l15 8-15 8zm0 5 13 7v13L1 26zm17 7 13-7v6l-13 7zm0 10 9-5v4l-9 5z"/></svg>Foundry Lab</div>',
    f'<svg viewBox="0 0 32 34" aria-hidden="true"><defs><linearGradient id="hot" x1="0" y1="0" x2="0" y2="1"><stop stop-color="#ffd27a"/><stop offset=".55" stop-color="#ff9a3d"/><stop offset="1" stop-color="#e2571c"/></linearGradient></defs><path fill="url(#hot)" d="{ANVIL}"/></svg><span>Anvil<small class="forge">Kernel Foundry</small></span></div>')
a=s.index('<div class="art" aria-hidden="true"><svg viewBox="0 0 410 270">');b=s.index('</svg></div>',a)+len('</svg></div>')
art=f'''<div class="art" aria-hidden="true"><svg viewBox="0 0 410 270">
<defs>
<radialGradient id="glow" cx=".5" cy=".5" r=".5"><stop stop-color="#ff8a2a" stop-opacity=".42"/><stop offset=".55" stop-color="#ff6a1a" stop-opacity=".12"/><stop offset="1" stop-color="#ff6a1a" stop-opacity="0"/></radialGradient>
<linearGradient id="iron" x1="0" y1="0" x2="0" y2="1"><stop stop-color="#5b524b"/><stop offset=".5" stop-color="#3a332e"/><stop offset="1" stop-color="#231e1b"/></linearGradient>
<linearGradient id="billet" x1="0" y1="0" x2="1" y2="0"><stop stop-color="#ffe9a8"/><stop offset=".5" stop-color="#ffb347"/><stop offset="1" stop-color="#ff6a1a"/></linearGradient>
<linearGradient id="wood" x1="0" y1="0" x2="1" y2="1"><stop stop-color="#8a5a34"/><stop offset="1" stop-color="#5a3820"/></linearGradient>
</defs>
<ellipse cx="205" cy="128" rx="200" ry="120" fill="url(#glow)"/>
<ellipse cx="205" cy="238" rx="120" ry="9" fill="#000" opacity=".35"/>
<g transform="translate(77 60) scale(8)"><path fill="url(#iron)" stroke="#7a6d62" stroke-width=".14" stroke-linejoin="round" d="{ANVIL}"/><path d="M12.500 8.300H29.700" stroke="#ffb561" stroke-width=".22" opacity=".8"/></g>
<rect x="196" y="112" width="92" height="12" rx="2" fill="url(#billet)"/><rect x="196" y="112" width="92" height="12" rx="2" fill="#fff" opacity=".12"/>
<g transform="rotate(-28 300 70)"><rect x="296" y="52" width="9" height="96" rx="3" fill="url(#wood)"/><rect x="272" y="30" width="58" height="30" rx="4" fill="url(#iron)" stroke="#7a6d62" stroke-width="1.100"/></g>
<g fill="#ffd27a"><circle cx="246" cy="96" r="2.400"/><circle cx="268" cy="80" r="1.700"/><circle cx="226" cy="78" r="1.500"/><circle cx="286" cy="98" r="1.300"/><circle cx="208" cy="94" r="1.200"/><circle cx="254" cy="60" r="1.100" opacity=".8"/><circle cx="196" cy="70" r="1" opacity=".7"/><circle cx="302" cy="118" r="1" opacity=".7"/></g>
<g stroke="#ffb347" stroke-width="1.300" stroke-linecap="round" opacity=".85"><path d="M236 104l-9-13M252 102l4-17M266 106l13-11M222 108l-16-7"/></g>
</svg></div>'''.replace('.500','.5').replace('.300','.3').replace('.700','.7').replace('.100','.1').replace('.400','.4').replace('.200','.2')
s=s[:a]+art+s[b:]
css='''
/* Anvil forge theme: soot and iron surfaces, ember accent, spark-yellow attention. --mint keeps its old name for the accent. */
:root{--ember:#ff9a3d;--spark:#ffe07a;--hot:linear-gradient(180deg,#ffc76b,#ff9a3d 55%,#ee6a22)}
body{background:radial-gradient(1200px 520px at 78% -8%,#2a1a10 0,transparent 62%),var(--bg);background-attachment:fixed}
header{border-bottom:1px solid #3a2a1e;box-shadow:0 1px 0 #ff9a3d14,0 12px 30px -24px #ff7a2a}
.logo span{display:grid;line-height:1.05}.logo .forge{font:600 10px/1.4 var(--mono);letter-spacing:1.6px;text-transform:uppercase;color:var(--sub)}
.logo svg{filter:drop-shadow(0 0 7px #ff7a2a66)}
.hero{background:radial-gradient(420px 260px at 80% 50%,#3a2010 0,transparent 70%),linear-gradient(110deg,#231d19 15%,#1d1815)}
.main{background:var(--hot);color:#2a1202;box-shadow:0 0 0 1px #ffb56155 inset,0 8px 26px -14px #ff7a2a}.main:hover{background:var(--hot);filter:brightness(1.1)}
.panel{box-shadow:0 1px 0 #ffffff08 inset}
progress::-webkit-progress-value{background:var(--hot)}.segment .allow,#saveSteps .done{background:linear-gradient(180deg,#ffc76b,#ff8a2a)}
@keyframes flicker{50%{filter:drop-shadow(0 0 11px #ff8a2a99)}}.logo svg{animation:flicker 3.2s ease-in-out infinite}
'''
sub('</style></head>',css+'</style></head>')
open(p,'w').write(s)
print('ok',len(s))
