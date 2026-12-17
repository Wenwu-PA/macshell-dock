"""Atomically replace only MacDock's entry point and IPC adapter. Preserve user data."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import time

home=Path.home()
share=Path(os.environ.get("XDG_DATA_HOME") or home/".local/share")
bridge=share/"noctalia/plugins/macdock/bridge.py"
launcher=home/".local/bin/macdock"
target=share/"macdock-native"
build=Path(os.environ.get("OUT") or Path(__file__).resolve().parents[2]/".build/panel").resolve()
unit="macdock.service"

def system(*args):
    return subprocess.check_output(["systemctl","--user",*args],text=True,timeout=30).strip()

def protect():
    # Earlier versions launched GUI programs in the service's cgroup. Keep those
    # programs alive on restart, scoped to this login and this service only.
    if system("show",unit,"-p","KillMode","--value")=="process": return
    path=Path(os.environ["XDG_RUNTIME_DIR"])/"systemd/user/macdock.service.d/90-preserve-applications.conf"
    path.parent.mkdir(parents=True,exist_ok=True)
    if not path.exists():
        with path.open("x") as f: f.write("[Service]\nKillMode=process\n")
    system("daemon-reload")
    if system("show",unit,"-p","KillMode","--value")!="process":
        raise RuntimeError("Cannot safely restart this session's dock")

def put(path,data):
    with tempfile.TemporaryDirectory(dir=path.parent) as temp:
        f=Path(temp)/path.name
        shutil.copy2(path,f)
        f.write_bytes(data)
        f.replace(path)

def check(native):
    for _ in range(28):
        time.sleep(.35)
        pid=int(system("show",unit,"-p","MainPID","--value"))
        if not pid: continue
        exe=Path(f"/proc/{pid}/exe").resolve()
        if native and exe!=target/"macdock": continue
        cmd=[str(launcher),"status"] if native else ["qs","-c","MacDock","ipc","call","health","ready"]
        result=subprocess.run(cmd,text=True,capture_output=True,timeout=5)
        if result.returncode:continue
        health=json.loads(result.stdout)
        if not health.get("ready"):continue
        layers=json.loads(subprocess.check_output(["hyprctl","-j","layers"]))
        owners={w.get("pid") for output in layers.values() for level in output["levels"].values() for w in level if w.get("namespace")=="macdock"}
        if owners!={pid}:continue
        if native:
            response=subprocess.check_output(["python3",bridge,"status"],timeout=6)
            if not json.loads(response).get("ready"):continue
        print("MacDock",pid,exe.name,health)
        return
    raise RuntimeError("MacDock failed health or layer check")

def digest(data):
    return hashlib.sha256(data).hexdigest()

def switch(rollback):
    if any(p.is_symlink() for p in (launcher,bridge,target)):
        raise RuntimeError("Unexpected symlink")
    old=[launcher.read_bytes(),bridge.read_bytes()]
    if rollback:
        hashes=json.loads((target/"installed.json").read_text())
        if list(map(digest,old))!=hashes:raise RuntimeError("Launcher or bridge changed. Preserve those edits before rollback.")
        new=[(target/f"backup-{i}").read_bytes() for i in range(2)]
    else:
        if target.exists() or b"quickshell/MacDock/runtime.py" not in old[0]:
            raise RuntimeError("Expected unmodified MacDock launcher and no existing installation")
        marker=b"def command(args):\n"
        if old[1].count(marker)!=1: raise RuntimeError("Unsupported Noctalia bridge")
        replacement=marker+b'''    # Native MacDock owns the session bus endpoint.
    if args[:5]==["qs","-c","MacDock","ipc","call"]:
        action={("health","ready"):"status",("lifecycle","stop"):"stop",("settings","open"):"settings",("settings","toggle"):"toggle"}.get(tuple(args[5:]))
        if action: args=[str(Path.home()/".local/bin/macdock"),action]
'''
        script=b'''#!/bin/sh
set -eu
cd "${XDG_DATA_HOME:-$HOME/.local/share}/macdock-native"
export QT_QPA_PLATFORM=wayland
case "${1:-start}" in
    start) ./macdock status >/dev/null 2>&1 && exit 0
           exec ./macdock ;;
    *) exec ./macdock "$@" ;;
esac
'''
        new=[script,old[1].replace(marker,replacement)]
        compile(new[1],str(bridge),"exec")
    if system("is-active",unit)!="active":raise RuntimeError("Expected active MacDock")
    with tempfile.TemporaryDirectory(dir=share) as temp:
        staged=Path(temp)/"panel"
        if not rollback:
            staged.mkdir()
            for item in build.iterdir():
                if item.name in ("lib","lang"):shutil.copytree(item,staged/item.name)
                elif item.name in ("macdock","macdock-icons","config_store.py") or item.suffix in (".qml",".js"):
                    shutil.copy2(item,staged/item.name)
            for name in ("macdock","macdock-icons","shell.qml","lib/libLayerShellQtInterface.so.6"):
                if not (staged/name).is_file():raise RuntimeError("Missing "+name)
            for i,data in enumerate(old):(staged/f"backup-{i}").write_bytes(data)
            (staged/"installed.json").write_text(json.dumps(list(map(digest,new))))
        protect()
        if not rollback:staged.rename(target)
        try:
            for path,data in zip((launcher,bridge),new):put(path,data)
            system("restart",unit)
            check(not rollback)
        except BaseException:
            for path,data in zip((launcher,bridge),old):put(path,data)
            system("restart",unit)
            check(rollback)
            if not rollback:target.rename(staged)
            raise
        if rollback:target.rename(staged)

if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rollback",action="store_true")
    switch(parser.parse_args().rollback)
