#!/usr/bin/env python3
"""Install Foundry Lab 1.0 from the downloaded archive, in standby.
No kernel job, container, MCP override, or MCP restart until the owner enables it.
Usage: python3 ~/Downloads/Foundry-Setup.py
"""
from pathlib import Path
import contextlib, hashlib, json, os, platform, re, shutil, subprocess, sys, tempfile, time, zipfile
EXPECTED = 'bbe812a166ef1146c2de9e5d7300a3960e5319fa14bac8ea93bfb803d014b489'
HOME = Path.home()
DEST = HOME/'.local/share/foundry-lab'
SELF = Path(__file__).resolve()
INTERNAL = DEST/'src/standby.py'
STANDBY = DEST/'standby'
SHORTCUT = 'Foundry Lab.desktop'

def check(ok, why):
    if not ok:
        raise RuntimeError(why)

def digest(path):
    with path.open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()

def user_dir(which, fallback):
    if shutil.which('xdg-user-dir'):
        r = subprocess.run(['xdg-user-dir',which],capture_output=True,text=True,timeout=5)
        val = r.stdout.strip()
        if not r.returncode and val and Path(val).is_absolute() and Path(val) != HOME:
            return Path(val)
    return HOME/fallback

def imports(root):
    sys.path.insert(0,str(root/'src'))
    import host, owner, controller
    return host, owner, controller

def get_archive(work):
    for directory in dict.fromkeys([SELF.parent,user_dir('DOWNLOAD','Downloads'),HOME/'Downloads']):
        if not directory.is_dir():continue
        candidates=[directory/'Foundry-Lab.zip', *sorted(directory.glob('Foundry-Lab (*).zip'))]
        for z in candidates:
            if not z.is_file() or z.stat().st_size!=64459397:continue
            # Verify exactly the bytes we unpack, even if the download is replaced mid-copy.
            with z.open('rb') as f:
                if hashlib.file_digest(f,'sha256').hexdigest()!=EXPECTED:continue
                f.seek(0)
                with zipfile.ZipFile(f) as package:
                    for entry in package.infolist():
                        name=Path(entry.filename)
                        check(not name.is_absolute() and '..' not in name.parts,'Invalid archive path')
                        package.extract(entry,work)
                check(digest(work/'runtime.tar.gz')==(work/'proof/runtime.sha256').read_text().strip(),'Runtime checksum mismatch')
            print('Verified the original package',z,flush=True)
            return
    raise RuntimeError('Place the original Foundry-Lab.zip next to this helper. The expected 1.0 archive was not found or its SHA-256 differs.')

def write_new(p, body, mode=0o600):
    p.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
    with p.open('x') as f:
        os.fchmod(f.fileno(),mode)
        f.write(body);f.flush();os.fsync(f.fileno())

def checked_copy(p,expected):
    return p.is_file() and not p.is_symlink() and digest(p)==expected

def desktop_copy(src, dest):
    if dest.is_symlink() or dest.exists():
        check(checked_copy(dest,digest(src)),'Desktop shortcut already exists with different contents. Left it untouched at '+str(dest))
        dest.chmod(0o700)
    else:write_new(dest,src.read_text(),0o700)
    print('Desktop shortcut',dest)

def refresh_menu():
    if shutil.which('kbuildsycoca6'):
        try:subprocess.run(['kbuildsycoca6','--noincremental'],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=15)
        except (OSError,subprocess.TimeoutExpired):pass

# Only the front-end standby state changes. The kernel images and comparison code stay byte-identical.
VIEW = """
 if(s.standby){
   str('eyebrow',waiting?'Enabling':'Standby');
   str('headline',waiting?'Connecting the lab':'Lab installed');
   str('description',waiting?'Checking the local proxy and its tools.':ue?'Unreal is running. You can enable the lab when it closes.':'Your existing MCP service is unchanged. Let AssCode finish, then enable the lab when you are ready.');
   str('mcp',waiting?'Connecting':'Separate from lab');
   str('hint',waiting?'Checking tool access':'Enabling restarts Foundry MCP once');
   put('toggle','<svg viewBox="0 0 24 24" aria-hidden="true">'+symbol+'</svg>'+(waiting?'Enabling…':'Enable lab'));
   str('resourceNote','No guest or container is running. The limits apply when you start a test.');
   put('queue','<p class="small">No work will start until you enable the lab and a test is submitted.</p>');
 }
"""

def prepare():
    check(sys.version_info>=(3,11),'Python 3.11 or newer required')
    check(os.geteuid()!=0,'Use your desktop account without sudo')
    check(sys.platform=='linux' and platform.machine()=='x86_64','Requires 64-bit x86 Linux')
    check(re.fullmatch('/[A-Za-z0-9_./-]+',str(HOME)),'Unsupported home directory')
    check(shutil.which('systemctl') and Path('/usr/bin/python3').exists(),'Requires systemd and the system Python')
    desktop=user_dir('DESKTOP','Desktop')/SHORTCUT
    if DEST.exists() or DEST.is_symlink():
        entry=HOME/'.local/share/applications/foundry-lab.desktop'
        check(not DEST.is_symlink() and entry.is_file() and not entry.is_symlink() and
              ('Exec="'+str(HOME/'.local/bin/foundry-lab')+'" open') in entry.read_text(),
              'An incomplete or different installation exists. No changes made.')
        desktop_copy(entry,desktop)
        print('Already installed. Left all services and running work unchanged.')
        return
    DEST.parent.mkdir(parents=True,exist_ok=True)
    check(shutil.disk_usage(DEST.parent).free>160*1024*1024,'Insufficient space to stage the lab')
    with tempfile.TemporaryDirectory(prefix='foundry-setup-',dir=DEST.parent) as d:
        root=Path(d)/'app';root.mkdir()
        get_archive(root)
        h,o,c=imports(root)
        check(o.APP==DEST,'Installation path mismatch')
        check(not o.SAVE.exists() and not h.DROP.exists(),'An existing Foundry Lab configuration needs attention. No changes made.')
        paths=o.definitions()
        drop=paths.pop(h.DROP)
        paths[o.UNITFILE]=paths[o.UNITFILE].replace(str(DEST/'src/controller.py'),str(INTERNAL)+'" "serve')
        paths[o.CLI]=paths[o.CLI].replace(str(DEST/'src/owner.py'),str(INTERNAL))
        paths[desktop]=paths[o.ENTRY]
        for p in paths:
            check(not p.exists() and not p.is_symlink(),'Existing file left untouched at '+str(p))
        check(not h.STORE.exists() or not (h.STORE/'journal.sqlite').exists() or not list((h.STORE/'logs').glob('*.live')),
              'An earlier worker may be unfinished. Check the existing lab before reinstalling.')
        loaded=subprocess.run(['systemctl','--user','show',h.UNIT,'--property=LoadState','--value'],
                              stdout=subprocess.PIPE,text=True,timeout=10).stdout.strip()
        check(loaded=='not-found','Another Foundry Lab unit is already registered. Left it untouched.')
        page=root/'assets/index.html'
        html=page.read_text()
        at=" str('version','Bundle "
        check(html.count(at)==1,'Unexpected dashboard layout')
        page.write_text(html.replace(at,VIEW+at,1))
        shutil.copyfile(SELF,root/'src/standby.py')
        write_new(root/'lab-proxy.json',h.encode(o.config()))
        write_new(root/'standby','Awaiting Enable lab\n')
        write_new(root/'STANDBY.txt','Open Foundry Lab from the app menu or your Desktop. Enable lab is the first action that changes Foundry MCP. The prior README describes the original immediate installer. Uninstall with ~/.local/bin/foundry-lab uninstall.\n')
        meta={'desktop':str(desktop),'hashes':{str(k):hashlib.sha256(v.encode()).hexdigest() for k,v in [*paths.items(),(h.DROP,drop)]}}
        written=[];enabled=False
        h.STORE.mkdir(mode=0o700,parents=True,exist_ok=True)
        root.rename(DEST)
        try:
            for p,body in paths.items():
                write_new(p,body,0o700 if p in (o.CLI,desktop) else 0o600)
                written.append(p)
            write_new(o.SAVE,h.encode(meta))
            written.append(o.SAVE)
            if shutil.which('desktop-file-validate'):
                h.run('desktop-file-validate',str(o.ENTRY),str(desktop))
            h.ctl('daemon-reload')
            enabled=True;h.ctl('enable','--now',h.UNIT)
            s=o.wait_for(o.dashboard,25)
            check(s.get('standby') and s['phase']=='paused' and not s['worker'],'Could not confirm standby')
        except BaseException:
            if enabled:
                with contextlib.suppress(Exception):h.ctl('disable','--now',h.UNIT)
            for p in reversed(written):
                if p==o.SAVE or checked_copy(p,meta['hashes'][str(p)]):p.unlink(missing_ok=True)
            if DEST.is_dir():DEST.rename(root)
            with contextlib.suppress(Exception):h.ctl('daemon-reload')
            raise
        refresh_menu()
        print('Foundry Lab installed in standby. Existing MCP and AssCode were left alone.')
        print('Menu entry',o.ENTRY)
        print('Desktop shortcut',desktop)
        print('When ready, select Enable lab. No tests start automatically.')
        try:o.display()
        except Exception as exc:print('Use the desktop icon to open the dashboard.',exc)

def preflight(h,o):
    check(Path('/sys/fs/cgroup/cgroup.controllers').is_file(),'cgroup v2 is required')
    check(Path('/usr/bin/node').exists() and shutil.which('podman'),'Install system Node.js and Podman first')
    check(h.NODE.is_file() and o.FS.is_file(),'The pinned Foundry Service v2 installation is missing')
    unit=o.UNITFILE.parent/h.OLD
    check(unit.is_file() and str(h.NODE) in unit.read_text(),'The original MCP service differs. Left it alone.')
    desired={'mcpServers':{'foundry':{'command':'/usr/bin/node','args':[str(o.FS),'--read-only','--confine-roots',*map(str,h.SCOPES)]}}}
    check(json.loads((h.PIN/'foundry.json').read_text())==desired,'Foundry MCP roots changed. No override was written.')
    check(all(p.is_dir() and p.resolve()==p for p in h.SCOPES),'Missing original Foundry project roots')
    check(not h.DROP.exists() and not h.DROP.is_symlink(),'An MCP override already exists. Inspect it before enabling.')
    overrides=h.ctl('show',h.OLD,'--property=DropInPaths','--value').split()
    check(all(k.startswith('/usr/lib/systemd/user/service.d/') for k in overrides),'Another MCP override is already installed.')
    check(o.disk_free(),'Keep at least 1.5 GiB free for the worker')
    check(not h.unreal(),'Unreal is active')
    host=json.loads(h.run('podman','--remote=false','info','--format','json',timeout=30))['host']
    check(host['security']['rootless'] and host['cgroupVersion']=='v2','Requires rootless Podman and cgroup v2')
    check(not h.unreal(),'Unreal started during preflight')

def rollback_proxy(h,meta):
    check(checked_copy(h.DROP,meta['hashes'][str(h.DROP)]),'Local MCP override was changed. Review it before rollback.')
    h.ctl('stop',h.OLD)
    h.DROP.unlink()
    h.ctl('daemon-reload')
    if not meta['enabled']:h.ctl('disable',h.OLD)
    if meta['active']:h.ctl('start',h.OLD)

def standby_class(h,o,c):
    class Staged(c.Lab):
        def __init__(self):
            super().__init__()
            if STANDBY.exists():
                self.stop.set()
                self.update('paused',5,'Waiting for the owner')
                self.book.event('lab','Standby','No worker started. Existing MCP is separate.')
        def status(self):
            return super().status()|{'standby':STANDBY.exists()}
        def pause(self,reason,recover=False):
            if STANDBY.exists():return
            return super().pause(reason,recover)
        def reopen(self):
            if not STANDBY.exists():return super().reopen()
            changed=False
            try:
                preflight(h,o)
                check(not self.pending and not self.book.jobs(True),'Earlier unfinished work detected. Review before enabling.')
                meta=json.loads(o.SAVE.read_text())
                drop=o.definitions()[h.DROP]
                check(hashlib.sha256(drop.encode()).hexdigest()==meta['hashes'][str(h.DROP)],'Unexpected proxy command')
                meta.update(active=o.active('is-active'),enabled=o.active('is-enabled'))
                h.atomic(o.SAVE,h.encode(meta))
                check(not h.unreal(),'Unreal active')
                write_new(h.DROP,drop);changed=True
                h.GUARD.unlink(missing_ok=True)
                h.ctl('daemon-reload')
                if not meta['enabled']:h.ctl('enable',h.OLD)
                h.ctl('restart',h.OLD)
                o.wait_for(o.probe,30)
                o.probe(origin=o.ORIGINS[1])
                with self.lock:
                    check(not h.unreal(),'Unreal started during activation')
                    self.book.event('owner','Enabled','Verified ten read-only tools and six lab tools')
                    STANDBY.unlink()
                    self.online=True;self.stop.clear()
                    self.update('open',0,'Ready for work')
            except Exception as exc:
                why=c.refuse(exc)
                self.stop.set()
                if changed:
                    try:rollback_proxy(h,meta)
                    except Exception as err:why+=' • Check MCP rollback • '+c.refuse(err)
                self.update('paused',5,'Enable failed',why)
                self.book.event('lab','Enable failed',why)
    return Staged

def uninstall(h,o):
    meta=json.loads(o.SAVE.read_text())
    manifest=meta['hashes']
    pending=STANDBY.exists()
    managed=[o.CLI,o.ENTRY,o.UNITFILE,Path(meta['desktop'])]
    for p in managed:
        if p.exists() or p.is_symlink():
            check(checked_copy(p,manifest[str(p)]),'Local edits at '+str(p)+' were left alone.')
    if pending:
        if h.DROP.exists():raise RuntimeError('An unexpected MCP override exists. Check it first.')
    else:
        check(checked_copy(h.DROP,manifest[str(h.DROP)]),'MCP override changed. Left it alone.')
        o.dashboard('pause');o.wait_for(lambda:o.ensure_state('paused'),85)
        # Stop the lab controller before restarting the original service.
        h.ctl('disable','--now',h.UNIT)
        rollback_proxy(h,meta)
    if pending:h.ctl('disable','--now',h.UNIT)
    for p in managed:
        if checked_copy(p,manifest[str(p)]):p.unlink()
    h.ctl('daemon-reload')
    dest=DEST.with_name('foundry-lab.retired-'+str(time.time_ns()))
    DEST.rename(dest);o.SAVE.unlink()
    refresh_menu()
    print('Removed the lab launchers. Kept evidence and retired app files at',dest)

def main():
    os.umask(0o077)
    if SELF!=INTERNAL:
        check(len(sys.argv)==1,'Run the helper without arguments')
        prepare();return
    h,o,c=imports(DEST)
    action=sys.argv[1] if len(sys.argv)==2 else 'open'
    if action=='serve':
        c.Lab=standby_class(h,o,c)
        c.serve()
    elif action=='uninstall':uninstall(h,o)
    elif action=='resume' and STANDBY.exists():
        o.dashboard('resume')
        def ready():
            s=o.dashboard()
            check(s['phase']!='opening','Waiting for the proxy')
            return s
        s=o.wait_for(ready,110)
        check(s['phase']=='open',s['error'] or s['message']);o.show(s)
    elif action in ('open','status','verify','pause','resume'):
        o.main(action)
    else:raise ValueError('Use open, status, pause, resume, verify or uninstall')

if __name__=='__main__':
    try:main()
    except Exception as exc:
        print('Foundry setup stopped •',exc,file=sys.stderr)
        sys.exit(1)
