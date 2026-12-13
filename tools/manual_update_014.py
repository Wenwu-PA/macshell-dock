#!/usr/bin/env python3
"""Run from the local Wayland terminal. No sudo, publication or background daemon."""
import argparse
import configparser
import datetime as dt
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import shlex
import signal
import subprocess
import sys
import tempfile
import time
import tomllib

ROOT = Path(__file__).resolve().parents[1]
APP_ID = 'io.github.frostlinuxdev.Nadare'
SERVICE = 'macdock.service'
PLUGIN = 'wenwu/macdock'
HEALTH = ['qs', '-c', 'MacDock', 'ipc', 'call', 'health', 'ready']


def run(argv, *, check=True, timeout=30):
    process = subprocess.Popen([str(a) for a in argv], cwd=ROOT, text=True,
        encoding='utf-8', errors='replace', stdout=subprocess.PIPE,
        stderr=subprocess.PIPE, start_new_session=True)
    try:
        stdout, stderr = process.communicate(timeout=timeout)
    except BaseException:
        try: os.killpg(process.pid, signal.SIGTERM)
        except ProcessLookupError: pass
        try: process.communicate(timeout=5)
        except subprocess.TimeoutExpired:
            try: os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError: pass
            process.communicate()
        raise
    result = subprocess.CompletedProcess(argv, process.returncode, stdout, stderr)
    if check and result.returncode:
        raise RuntimeError(f'{argv[0]} {argv[1:]}: exit {result.returncode}\n{stderr or stdout}')
    return result


def xdg(name, fallback):
    path = Path(os.environ.get(name, str(Path.home()/fallback)))
    if not path.is_absolute(): raise RuntimeError(name+' must be absolute')
    return path


def paths():
    config = xdg('XDG_CONFIG_HOME', '.config')
    data = xdg('XDG_DATA_HOME', '.local/share')
    state = xdg('XDG_STATE_HOME', '.local/state')/'macdock'
    return state, {
        'dock': config/'quickshell/MacDock', 'plugin': data/'noctalia/plugins/macdock',
        'settings': config/'macdock/settings.json', 'pins': config/'macdock/pinned.json',
        'owner': state/'integration-owned', 'unit': config/'systemd/user/macdock.service',
        'launcher': Path.home()/'.local/bin/macdock',
        'nadare': data/'applications'/(APP_ID+'.desktop'),
    }


def atomic_bytes(path, content, mode=0o600):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp = tempfile.mkstemp(prefix='.macdock-manual-', dir=path.parent)
    try:
        with os.fdopen(fd, 'wb') as stream:
            stream.write(content); stream.flush(); os.fsync(stream.fileno())
        os.chmod(temp, mode)
        os.replace(temp, path)
    finally:
        if os.path.exists(temp): os.unlink(temp)


def write_json(path, value):
    atomic_bytes(path, (json.dumps(value, ensure_ascii=False, indent=2)+'\n').encode())


def plugin_enabled():
    value = tomllib.loads(run(['noctalia','msg','config-get','plugins']).stdout)
    return PLUGIN in value.get('enabled', [])


def service_info():
    result = run(['systemctl','--user','show',SERVICE,'--property=ActiveState',
                  '--property=MainPID','--property=ControlGroup'])
    info = dict(line.split('=',1) for line in result.stdout.splitlines() if '=' in line)
    if info.get('ActiveState')!='active' or int(info.get('MainPID','0'))<=0:
        raise RuntimeError('macdock.service is not active: '+result.stdout)
    return info


def ready():
    reason = 'No Dock response'
    for _ in range(24):
        result = run(HEALTH, check=False, timeout=5)
        try:
            value = json.loads(result.stdout)
            if result.returncode==0 and value.get('app')=='MacDock' and value.get('ready') and value.get('items',0)>0:
                return value
        except ValueError: pass
        reason = result.stderr or result.stdout or reason
        time.sleep(.5)
    raise RuntimeError('Dock did not become ready: '+reason)


def one_instance():
    instances = json.loads(run(['qs','list','-c','MacDock','--json','--any-display']).stdout)
    if not isinstance(instances,list) or len(instances)!=1:
        raise RuntimeError('Expected exactly one live MacDock configuration; inspect qs list -c MacDock --json')


def desktop_body(raw):
    """Keep every byte except the main Icon line; do not erase other user edits."""
    lines = raw.decode('utf-8').splitlines(keepends=True)
    section = ''; icon = None; body = []
    for line in lines:
        if line.strip().startswith('['): section = line.strip()
        if section=='[Desktop Entry]' and re.match(r'^\s*Icon\s*=',line):
            if icon is not None: raise RuntimeError('Duplicate main Icon key')
            icon = line.split('=',1)[1].strip()
        else: body.append(line)
    if not icon: raise RuntimeError('Desktop entry has no main Icon key')
    return ''.join(body), icon


def nadare_plan(target, settings):
    if not target.exists(): return None
    if target.is_symlink(): raise RuntimeError('Nadare desktop override is a symlink; leaving it untouched')
    for key in settings.get('iconOverrides', {}):
        if key.casefold() in (APP_ID.casefold(), (APP_ID+'.desktop').casefold()):
            raise RuntimeError('Nadare has an explicit custom icon; not removing an intentional override')
    candidates = [Path.home()/'.local/share/flatpak/exports/share/applications'/(APP_ID+'.desktop'),
                  Path('/var/lib/flatpak/exports/share/applications')/(APP_ID+'.desktop')]
    exported = next((p for p in candidates if p.is_file()), None)
    if exported is None: raise RuntimeError('Original Nadare Flatpak desktop entry was not found')
    original_body, original_icon = desktop_body(exported.read_bytes())
    local_body, local_icon = desktop_body(target.read_bytes())
    known_icons = {xdg('XDG_DATA_HOME','.local/share')/'icons'/(APP_ID+'.png'),
                   Path.home()/'.local/share/icons'/(APP_ID+'.png')}
    if original_body!=local_body or Path(local_icon) not in known_icons or local_icon==original_icon:
        raise RuntimeError('Nadare override is not the known Icon-only workaround; no file will be deleted')
    return {'exported':str(exported), 'desktop_sha256':hashlib.sha256(target.read_bytes()).hexdigest()}


def verify_preserved(before, after, pins_before, pins_after):
    # Use the existing migration's retirement list, not a second settings schema.
    sys.path.insert(0,str(ROOT/'tools'))
    from migrate_native import REMOVED
    volatile = {'runtimeMonitor','appearanceMode','darkMode','accent','backgroundTint','tintMode','dockStyle'}
    if before.get('noctaliaDockColorSync',True):
        volatile.update(('iconTint','iconTintColor','iconTintStrength'))
    changed = [key for key,value in before.items() if key not in REMOVED and not key.startswith('barGlass')
               and key not in volatile and after.get(key)!=value]
    if changed: raise RuntimeError('User preferences changed unexpectedly: '+', '.join(changed))
    if pins_before!=pins_after: raise RuntimeError('pinned.json changed unexpectedly')
    if after.get('dockStyle')!='native': raise RuntimeError('Dock is not in Native Blur mode')


def sample_resources(seconds=20):
    info = service_info()
    cg = Path('/sys/fs/cgroup')/info['ControlGroup'].lstrip('/')
    if not str(info['ControlGroup']).startswith('/') or not cg.is_dir():
        raise RuntimeError('Cannot find macdock.service cgroup')
    identity = cg.stat().st_ino
    def snapshot():
        if cg.stat().st_ino!=identity: raise RuntimeError('Service restarted during measurement')
        pids = set()
        for file in [cg/'cgroup.procs', *cg.glob('**/cgroup.procs')]:
            pids.update(file.read_text().split())
        rss = pss = covered = 0
        for pid in pids:
            try:
                text = (Path('/proc')/pid/'smaps_rollup').read_text()
                values = {k:int(v) for k,v in re.findall(r'^(Rss|Pss):\s+(\d+) kB$',text,re.M)}
                rss += values['Rss']; pss += values['Pss']; covered += 1
            except (OSError,KeyError): pass
        cpu = dict(line.split() for line in (cg/'cpu.stat').read_text().splitlines())
        return {'time':time.monotonic(),'cpu':int(cpu['usage_usec']),
            'memory':int((cg/'memory.current').read_text()),'processes':len(pids),
            'rss_kib':rss if covered==len(pids) else None,
            'pss_kib':pss if covered==len(pids) else None}
    samples = [snapshot()]; start = samples[0]['time']
    for n in range(1,seconds+1):
        time.sleep(max(0,start+n-time.monotonic())); samples.append(snapshot())
    if service_info()['MainPID']!=info['MainPID']: raise RuntimeError('MainPID changed during measurement')
    elapsed = samples[-1]['time']-start
    if samples[-1]['cpu']<samples[0]['cpu']: raise RuntimeError('CPU accounting reset during measurement')
    return {'seconds':elapsed,'cpu_one_core_percent':(samples[-1]['cpu']-samples[0]['cpu'])/(elapsed*10000),
        'cgroup_memory_mib_range':[min(s['memory'] for s in samples)/1048576,max(s['memory'] for s in samples)/1048576],
        'rss_mib_range':None if any(s['rss_kib'] is None for s in samples) else [min(s['rss_kib'] for s in samples)/1024,max(s['rss_kib'] for s in samples)/1024],
        'pss_mib_range':None if any(s['pss_kib'] is None for s in samples) else [min(s['pss_kib'] for s in samples)/1024,max(s['pss_kib'] for s in samples)/1024],
        'process_count_range':[min(s['processes'] for s in samples),max(s['processes'] for s in samples)]}


def restore_copy(source, target):
    if source.is_dir():
        stage = Path(tempfile.mkdtemp(prefix='.macdock-restore-',dir=target.parent))
        shutil.rmtree(stage)
        shutil.copytree(source,stage,symlinks=True)
        old = target.with_name(target.name+'.manual-rollback-old')
        if old.exists(): raise RuntimeError('Rollback holding directory already exists: '+str(old))
        if target.exists(): target.rename(old)
        try: stage.rename(target)
        except BaseException:
            if old.exists(): old.rename(target)
            raise
        if old.exists(): shutil.rmtree(old)
    else: atomic_bytes(target,source.read_bytes(),source.stat().st_mode & 0o777)


def rollback(backup, targets):
    safe_targets(targets)
    record = json.loads((backup/'receipt.json').read_text())
    if record['paths']!={k:str(v) for k,v in targets.items()}: raise RuntimeError('Rollback XDG paths differ from the original run')
    if record.get('status')=='rolled_back': print('Откат уже выполнен:',backup,flush=True);return
    print('Выполняется полный откат:',backup,flush=True)
    failures = []
    def attempt(label, action):
        try: action()
        except Exception as error: failures.append(label+': '+str(error))
    # Disable only MacDock, then stop only its own unit before restoring files.
    run(['noctalia','msg','plugins','disable',PLUGIN])
    run(['systemctl','--user','stop',SERVICE])
    if run(HEALTH,check=False).returncode==0:
        raise RuntimeError('Dock still responds after unit stop; refusing a live file replacement. Backup: '+str(backup))
    for key,target in targets.items():
        if key=='nadare': continue
        if record['present'][key]: attempt('restore '+key,lambda k=key,t=target:restore_copy(backup/k,t))
        elif target.exists(): attempt('remove newly created '+key,lambda t=target:shutil.rmtree(t) if t.is_dir() else t.unlink())
    if failures:
        record['status']='rollback_failed';record['rollback_errors']=failures
        write_json(backup/'receipt.json',record)
        raise RuntimeError('File restoration incomplete; Dock kept stopped to avoid mixed versions: '+ '; '.join(failures)+'; backup: '+str(backup))
    if record.get('nadare_retired'):
        target=targets['nadare']; saved=(backup/'nadare').read_bytes()
        if target.exists() and target.read_bytes()!=saved:
            failures.append('Nadare desktop changed externally; original retained in backup, newer file not overwritten')
        elif not target.exists(): attempt('restore Nadare override',lambda:restore_copy(backup/'nadare',target))
    attempt('daemon-reload',lambda:run(['systemctl','--user','daemon-reload']))
    attempt('enable plugin',lambda:run(['noctalia','msg','plugins','enable',PLUGIN]))
    attempt('reload plugin',lambda:run(['noctalia','msg','config-reload']))
    run(['systemctl','--user','reset-failed',SERVICE],check=False)
    attempt('restart old Dock',lambda:run(['systemctl','--user','restart',SERVICE],timeout=45))
    attempt('old Dock readiness',ready)
    record['status']='rollback_failed' if failures else 'rolled_back'
    record['rollback_errors']=failures;write_json(backup/'receipt.json',record)
    if failures: raise RuntimeError('Откат требует внимания:\n'+'\n'.join(failures)+'\nРезервная копия: '+str(backup))
    print('Предыдущие Dock, плагин, настройки и закрепления восстановлены.',flush=True)


def check_logs(backup, since, log, initial_stat):
    journal=run(['journalctl','--user','-u',SERVICE,'--since',since,'--no-pager','-o','cat']).stdout
    atomic_bytes(backup/'macdock-journal.log',journal.encode())
    recent=''
    if log.exists():
        stat=log.stat()
        offset=initial_stat[1] if initial_stat and stat.st_ino==initial_stat[0] and stat.st_size>=initial_stat[1] else 0
        with log.open('rb') as stream:stream.seek(offset);recent=stream.read().decode(errors='replace')
    atomic_bytes(backup/'noctalia-macdock.log',('\n'.join(line for line in recent.splitlines() if PLUGIN in line)+'\n').encode())
    errors=[line for line in recent.splitlines() if PLUGIN in line and any(t in line for t in ('[ERR]','read undeclared','disabled after','too many errors'))]
    errors += [line for line in journal.splitlines() if re.search(r'TypeError|ReferenceError|SyntaxError|Traceback|Failed to load configuration|Error decoding|Cannot open: file:',line,re.I)]
    if errors: raise RuntimeError('Новые ошибки в журналах:\n'+'\n'.join(errors[-8:]))


def safe_targets(targets):
    for target in targets.values():
        if any(p.is_symlink() for p in (target,*target.parents)):
            raise RuntimeError('Refusing symlink target: '+str(target))


def update(state, targets):
    print('Проверка локальной сессии. Не меняйте настройки Dock во время обновления.',flush=True)
    for name in ('WAYLAND_DISPLAY','XDG_RUNTIME_DIR','HYPRLAND_INSTANCE_SIGNATURE'):
        if not os.environ.get(name): raise RuntimeError(name+' is missing; use the local Hyprland terminal')
    for executable in ('bash','python3','systemctl','journalctl','noctalia','qs','hyprctl'):
        if not shutil.which(executable): raise RuntimeError('Missing command: '+executable)
    safe_targets(targets)
    manifest=tomllib.loads((ROOT/'noctalia/plugin/plugin.toml').read_text())
    if manifest.get('version')!='0.1.4': raise RuntimeError('This script requires prepared MacDock 0.1.4')
    run(['systemctl','--user','show','--property=Version','--value'])
    run(['noctalia','msg','plugins','list'])
    run(['hyprctl','-j','monitors'])
    if not plugin_enabled(): raise RuntimeError('Enable the existing MacDock plugin before running this update')
    service_info();ready();one_instance()
    for name in ('bar-restore.json','bar-native-rules.json','bar-glass-owned.json'):
        if (state/name).exists(): raise RuntimeError('Unresolved legacy Bar journal; refusing to alter Bar: '+str(state/name))
    settings=json.loads(targets['settings'].read_text());pins=targets['pins'].read_bytes()
    if not isinstance(settings,dict) or not isinstance(json.loads(pins),list): raise RuntimeError('Invalid settings/pins JSON')
    plan=nadare_plan(targets['nadare'],settings)
    backup=state/'manual-updates'/dt.datetime.now().strftime('%Y%m%d-%H%M%S-%f')
    backup.mkdir(parents=True,mode=0o700)
    record={'version':1,'paths':{k:str(v) for k,v in targets.items()},'present':{},'nadare_retired':False,'status':'backing_up'}
    for key,target in targets.items():
        record['present'][key]=target.exists()
        if target.is_dir(): shutil.copytree(target,backup/key,symlinks=True)
        elif target.exists(): shutil.copy2(target,backup/key)
    write_json(backup/'receipt.json',record)
    print('Резервная копия:',backup,flush=True)
    print('Ручной откат: '+shlex.join([sys.executable,str(Path(__file__).resolve()),'--rollback',str(backup)]),flush=True)
    print('Замер до обновления: 20 секунд…',flush=True)
    before=sample_resources();write_json(backup/'resources-before.json',before)
    run(['noctalia','msg','panel-close',PLUGIN+':control'])
    log=xdg('XDG_CACHE_HOME','.cache')/'noctalia/noctalia.log'
    initial_stat=(log.stat().st_ino,log.stat().st_size) if log.exists() else None
    since=dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%d %H:%M:%S UTC')
    try:
        record['status']='installing';write_json(backup/'receipt.json',record)
        print('Штатный установщик: --plugin-update…',flush=True)
        installed=run(['bash',ROOT/'install.sh','--plugin-update'],check=False,timeout=300)
        atomic_bytes(backup/'installer.log',(installed.stdout+installed.stderr).encode())
        print(installed.stdout,flush=True)
        if installed.returncode: raise RuntimeError('Установщик завершился с ошибкой:\n'+installed.stderr)
        for relative in ('icon_resolver.py',):
            expected=(ROOT/'app/MacDock'/relative).read_bytes()
            for path in (targets['dock']/relative,targets['plugin']/relative):
                if path.read_bytes()!=expected: raise RuntimeError('Installed resolver does not match prepared version: '+str(path))
        verify_preserved(settings,json.loads(targets['settings'].read_text()),pins,targets['pins'].read_bytes())
        if plan:
            if nadare_plan(targets['nadare'],settings)!=plan: raise RuntimeError('Nadare desktop changed during update')
            sys.path.insert(0,str(targets['dock']))
            from icon_resolver import Resolver
            resolver=Resolver();resolver.refresh()
            # Index the original entry only in memory to validate recovery first.
            entries=[e for e in resolver.entries if e['id']==APP_ID]
            if len(entries)!=1: raise RuntimeError('Nadare desktop identity is ambiguous')
            cp=configparser.ConfigParser(interpolation=None);cp.read(plan['exported'],encoding='utf-8')
            entries[0]['icon']=cp['Desktop Entry']['Icon']
            theme=next((line.split('IconTheme ',1)[1].strip() for line in (targets['dock']/'shell.qml').read_text().splitlines() if line.startswith('//@ pragma IconTheme ')),'hicolor')
            icon=resolver.resolve(APP_ID,theme=theme)
            if not icon or not icon.is_file(): raise RuntimeError('Original Nadare icon did not resolve; workaround kept')
            record['nadare_retired']=True;write_json(backup/'receipt.json',record)
            targets['nadare'].unlink() # backup retains the original; custom PNG is never removed
            print('Обход Nadare убран; desktop-файл сохранён в резервной копии.',flush=True)
        run(['systemctl','--user','restart',SERVICE],timeout=45)
        ready();service_info();one_instance()
        if not plugin_enabled(): raise RuntimeError('MacDock plugin is no longer enabled')
        run(['noctalia','msg','plugins','list'])
        print('Замер после обновления: 20 секунд…',flush=True)
        after=sample_resources();write_json(backup/'resources-after.json',after)
        ready();one_instance()
        verify_preserved(settings,json.loads(targets['settings'].read_text()),pins,targets['pins'].read_bytes())
        check_logs(backup,since,log,initial_stat)
        record['status']='automatic_checks_passed_visual_pending';write_json(backup/'receipt.json',record)
        print(json.dumps({'before':before,'after':after},ensure_ascii=False,indent=2),flush=True)
        print('Автоматические проверки пройдены. Визуально проверьте Nadare, остальные иконки, Control и анимации. Релиз не опубликован.',flush=True)
        print('Для ручного отката после визуальной проверки:\n'+shlex.join([sys.executable,str(Path(__file__).resolve()),'--rollback',str(backup)]),flush=True)
    except BaseException as error:
        try: atomic_bytes(backup/'failure.txt',str(error).encode())
        except OSError as log_error: print('Cannot write failure log:',log_error,file=sys.stderr)
        handlers={sig:signal.getsignal(sig) for sig in (signal.SIGINT,signal.SIGTERM)}
        for sig in handlers: signal.signal(sig,signal.SIG_IGN)
        try:
            try: rollback(backup,targets)
            except BaseException as rollback_error:
                print('ОТКАТ НЕ ПОЛНОСТЬЮ ЗАВЕРШЁН:',rollback_error,file=sys.stderr,flush=True)
        finally:
            for sig,handler in handlers.items(): signal.signal(sig,handler)
        raise


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--rollback',type=Path,help='Restore a backup made by this script')
    args=parser.parse_args()
    if os.getuid()==0: raise RuntimeError('Run as your regular user, without sudo')
    os.umask(0o077)
    state,targets=paths();state.mkdir(parents=True,exist_ok=True)
    with (state/'.manual-update.lock').open('a') as lock:
        try: fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError: raise RuntimeError('Another manual MacDock update is running')
        if args.rollback:
            backup=args.rollback.resolve()
            if backup.parent!=(state/'manual-updates').resolve(): raise RuntimeError('Not a manual-update backup directory')
            rollback(backup,targets)
        else: update(state,targets)

if __name__=='__main__':
    def interrupted(_signum,_frame): raise KeyboardInterrupt('Interrupted; restoring previous release')
    signal.signal(signal.SIGTERM,interrupted)
    try: main()
    except (Exception,KeyboardInterrupt) as error:
        print('MacDock update failed:',error,file=sys.stderr);sys.exit(1)
