"""Exercise real modal controls using Playwright. Synthetic responses only, no lab."""
from pathlib import Path
import os
import sys
from playwright.sync_api import sync_playwright, expect

def fixture():
    arms=['int_pow','int_sqrt','num_digits']
    recent=dict(id='test-job',kind='smoke',state='complete',finished=1,count=1,actor='owner',
                target='candidate',mode='tcg',detail='Software smoke test',attempts=1)
    turn=dict(seq=1,actor='codex',case='BUILDER',event=1,state='REPORTED',at=1000,model='fixture',
              text='Verified build',analysis='Proof line.\n'*100,sources=[],receipt='example',
              head='a'*64,chain='b'*64)
    cycle=dict(selected='c'*64,base=arms,linked=[],booted=[],next='native',missing=[],
               qualification={},config='a'*64,images={'candidate':'b'*64})
    relay=dict(phase='complete',active=False,live_head='a'*64,count=1,batch='fixture',
               ticket='4',history=[turn],clients=dict(codex=True,claude=True),cycle=cycle)
    return dict(now=10,since=1,heartbeat=10,engine=[],worker=None,queue=[],events=[],recent=[recent],
                error='',mcp=True,phase='open',guard=False,stage=5,relay=relay,bundle='b'*64,
                resources=dict(kvm=True,cpus=8,hostcpus=16,ram=32000,available=42000),
                coverage=dict(rust=arms,archives={'C':1137},members=1169))

def test(browser,path,touch):
    page=browser.new_page(viewport=dict(width=390,height=730) if touch else dict(width=1366,height=768),
                          has_touch=touch,is_mobile=touch,service_workers='block')
    page.set_default_timeout(3500)
    errors=[]
    page.on('pageerror',lambda error:errors.append(str(error)))
    state=fixture()
    unavailable=False
    def handle(route):
        req=route.request
        if req.url=='http://foundry.invalid/':
            return route.fulfill(content_type='text/html; charset=utf-8',body=path.read_text())
        if req.url=='http://foundry.invalid/state':
            return route.fulfill(json=state)
        if req.url=='http://foundry.invalid/control' and req.post_data_json['op']=='evidence':
            if unavailable:
                return route.fulfill(status=404,json=dict(error='Test log unavailable'))
            offset=req.post_data_json['args']['offset']
            return route.fulfill(json=dict(job=dict(attempts=[dict(slot=dict(arm='candidate'),status='complete')]),
                                 log='Page '+str(offset),attempt=1,next=0 if offset else 12288))
        errors.append(req.url)
        route.abort()
    page.route('**/*',handle)
    page.goto('http://foundry.invalid/')
    expect(page.locator('#headline')).to_have_text('Lab ready')
    # A dismissal over a control must never activate whatever lies under the modal.
    page.evaluate("""() => {
        const probe = document.createElement('button');
        probe.style.cssText='position:fixed;inset:0 auto auto 0;width:25px;height:25px;z-index:9999';
        probe.id='testUnderlay';
        probe.onclick=()=>probe.dataset.clicked='yes';
        document.body.appendChild(probe);
        if(document.elementFromPoint(4,4)!==probe)throw Error('Missing underlay');
    }""")
    assert page.locator('link[rel="icon"]').evaluate("""async link => {
        const icon=new Image(16,16);
        icon.src=link.href;
        await icon.decode();
        const canvas=document.createElement('canvas');
        canvas.width=canvas.height=16;
        const ctx=canvas.getContext('2d');
        ctx.drawImage(icon,0,0,16,16);
        const pixels=new Uint32Array(ctx.getImageData(0,0,16,16).data.buffer);
        return pixels.filter(p=>p===0xffc6e98c).length>=15;
    }""")
    # Use a delayed response fixture. Exercise the exact render path and decode the
    # tab icons at 16 px inside Chromium, even when headless pages always have focus.
    icons=page.evaluate("""() => {
        const link=document.querySelector('link[rel="icon"]');
        const read=()=>link.href;
        const hidden=Object.getOwnPropertyDescriptor(document,'hidden');
        const snapshot=last, active={...last.relay,phase:'building',batch:'new',active:true};
        try {
            Object.defineProperty(document,'hidden',{configurable:true,value:true});
            const idle=read();
            render({...snapshot,relay:active});
            const light=read();
            render({...snapshot,relay:active});
            const dark=read();
            render({...snapshot,relay:{...active,active:false,phase:'complete',count:2}});
            const blue=read();
            Object.defineProperty(document,'hidden',{configurable:true,value:false});
            Object.defineProperty(document,'hasFocus',{configurable:true,value:()=>true});
            window.dispatchEvent(new Event('focus'));
            return [idle,light,dark,blue,read()];
        } finally {
            if(hidden)Object.defineProperty(document,'hidden',hidden);
            else delete document.hidden;
            delete document.hasFocus;
            render(snapshot);
        }
    }""")
    assert len(set(icons))==4 and icons[0]==icons[-1]
    colors=page.evaluate("""async icons => Promise.all(icons.map(async src=>{
        const icon=new Image(16,16);
        icon.src=src;
        await icon.decode();
        const canvas=document.createElement('canvas');
        canvas.width=canvas.height=16;
        const ctx=canvas.getContext('2d');
        ctx.drawImage(icon,0,0,16,16);
        return [...ctx.getImageData(12,12,1,1).data];
    }))""",icons[1:4])
    assert colors==[[165,171,179,255],[56,60,66,255],[34,137,245,255]],colors
    dlg=page.get_by_role('dialog')
    close=dlg.get_by_role('button',name='Close',exact=True)
    def activate(control):
        if touch:control.tap()
        else:control.click()
    def outside():
        if touch:page.touchscreen.tap(4,4)
        else:page.mouse.click(4,4)
        expect(dlg).to_have_count(0)
        assert page.locator('#testUnderlay').get_attribute('data-clicked') is None
    for selector,title in [('#history','Recent runs'),('#turnResults','Turn history'),
                           ('#cycleInspect','Build details'),('[data-cmd="log"]','Evidence · test-job')]:
        def show():
            if selector.startswith('['):activate(page.locator('#history'))
            activate(page.locator(selector))
            expect(dlg).to_have_accessible_name(title)
            if selector.startswith('['):expect(page.locator('#raw')).to_contain_text('Page 0')
        show()
        expect(close).to_be_visible()
        assert close.inner_text()==''
        expect(close).to_have_css('background-color','rgb(202, 48, 57)')
        assert close.bounding_box()['height']>=(44 if touch else 36)
        activate(page.locator('#drawTitle'))
        expect(dlg).to_be_visible()
        if not touch:
            # Leave the host clipboard alone. Inspect the actual Ctrl+C event and
            # selected report text before canceling just this test copy.
            selected=page.locator('#drawBody').evaluate("""body=>{
                const range=document.createRange();
                range.selectNodeContents(body);
                const sel=getSelection();
                sel.removeAllRanges();sel.addRange(range);
                window.testCopy=null;
                window.addEventListener('copy',e=>{
                    window.testCopy={ignored:e.defaultPrevented,text:getSelection().toString()};
                    e.preventDefault();
                },{once:true});
                return sel.toString();
            }""")
            assert selected.strip()
            page.keyboard.press('Control+c')
            assert page.evaluate('window.testCopy')==dict(ignored=False,text=selected)
            page.evaluate('getSelection().removeAllRanges()')
            expect(dlg).to_be_visible()
        if title=='Turn history':
            before=close.bounding_box()
            assert page.locator('#drawBody').evaluate('e=>e.scrollTop=e.scrollHeight')>0
            assert page.locator('#drawBody').evaluate('e=>e.scrollTop')>0
            assert before==close.bounding_box()
        if selector.startswith('['):
            activate(page.locator('#next'))
            expect(page.locator('#raw')).to_contain_text('Page 12288')
            activate(page.locator('#previous'))
            expect(page.locator('#raw')).to_contain_text('Page 0')
        outside()
        show()
        activate(close)
        expect(dlg).to_have_count(0)
        if not touch:
            show()
            box=dlg.bounding_box()
            page.mouse.move(box['x']+18,box['y']+18)
            page.mouse.down()
            page.mouse.move(4,4,steps=5)
            page.mouse.up()
            expect(dlg).to_be_visible()
            page.keyboard.press('Escape')
            expect(dlg).to_have_count(0)
            if selector.startswith('#'):expect(page.locator(selector)).to_be_focused()
    unavailable=True
    activate(page.locator('#history'))
    activate(page.locator('[data-cmd="log"]'))
    expect(dlg).to_have_accessible_name('Unable to read evidence')
    expect(dlg).to_contain_text('Test log unavailable')
    outside()
    assert not errors, errors
    page.close()
    print('PASS browser tab states and popup controls', 'touch' if touch else 'desktop',path,flush=True)

if __name__=='__main__':
    assert __debug__
    paths=[Path(p) for p in sys.argv[1:]] or sorted(Path('cycle/stage').glob('*/*/assets/index.html'))
    assert paths
    with sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path=os.environ.get('FOUNDRY_TEST_CHROMIUM'))
        try:
            for path in paths:
                for touch in (False,True):test(browser,path,touch)
        finally:
            browser.close()
