"""Install or undo the optional C++ icon worker without replacing the Noctalia plugin."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import time

root = Path(__file__).resolve().parents[1]
dock = Path(os.getenv("XDG_CONFIG_HOME") or Path.home()/".config")/"quickshell/MacDock"
script = dock/"icon_resolver.py"
exe = dock/"macdock-icons"
entry = b"if __name__=='__main__':serve()"
hook = b'''if __name__ == "__main__":
    if not os.getenv("MACDOCK_PYTHON_ICONS"):
        try:
            binary = Path(__file__).resolve().with_name("macdock-icons")
            os.execv(binary, [str(binary), str(binary.with_name("shell.qml"))])
        except OSError as error:
            print("[macdock-icons] Python fallback:", error, file=sys.stderr)
    serve()'''

def service(action):
    subprocess.run(["systemctl", "--user", action, "macdock.service"], check=True, timeout=30)

def restart():
    # GUI applications started by the dock can remain in its control group.
    group = subprocess.check_output(["systemctl", "--user", "show", "macdock.service",
                                     "-p", "ControlGroup", "--value"], text=True).strip()
    if not group.endswith("/macdock.service"):
        raise RuntimeError("Unexpected systemd control group")
    main = int(subprocess.check_output(["systemctl","--user","show","-p","MainPID","--value","macdock.service"]))
    for procs in (Path("/sys/fs/cgroup")/group.lstrip("/")).rglob("cgroup.procs"):
        for pid in procs.read_text().split():
            if int(pid)==main:
                continue
            try:
                args = Path(f"/proc/{pid}/cmdline").read_bytes().split(b"\0")
            except FileNotFoundError:
                continue
            if (os.fsencode(script) not in args and
                Path(os.fsdecode(args[0])).name not in ("macdock-icons","inotifywait")):
                raise RuntimeError("Other applications are running in the dock service")
    service("restart")

def check(native):
    for _ in range(24):
        time.sleep(.5)
        status = subprocess.run(["qs", "-c", "MacDock", "ipc", "call", "health", "ready"],
                                capture_output=True, text=True, timeout=4)
        if status.returncode or not status.stdout.strip():
            continue
        data = json.loads(status.stdout)
        if not data["ready"]:
            continue
        pid = int(subprocess.check_output(["systemctl","--user","show","-p","MainPID","--value","macdock.service"]))
        children = Path(f"/proc/{pid}/task/{pid}/children").read_text().split()
        active = any(Path(f"/proc/{p}/exe").resolve()==exe.resolve() for p in children)
        python = False
        for p in children:
            try:
                python |= os.fsencode(script) in Path(f"/proc/{p}/cmdline").read_bytes().split(b"\0")
            except FileNotFoundError:
                continue
        if active == native and python != native:
            print("Ready",pid,"items",data["items"],"native icons",active)
            return
    raise RuntimeError("MacDock did not become ready")

def install(undo):
    original=script.read_bytes()
    if script.is_symlink() or exe.is_symlink():
        raise SystemExit("Unexpected symlink")
    if undo:
        if original.count(hook)!=1: raise SystemExit("No managed worker installed")
        updated=original.replace(hook,entry)
    else:
        if original.count(entry)!=1 or exe.exists():
            raise SystemExit("Expected the original icon worker and no existing binary")
        updated=original.replace(entry,hook)
    compile(updated, str(script), "exec")
    service("is-active")
    with tempfile.TemporaryDirectory(dir=dock.parent) as temp:
        stage=Path(temp)
        shutil.copy2(script,stage/"original")
        shutil.copy2(script,stage/"script")
        (stage/"script").write_bytes(updated)
        if not undo: shutil.copy2(root/".build/native/macdock-icons",stage/"binary")
        try:
            if undo and exe.exists(): exe.rename(stage/"binary")
            elif not undo: (stage/"binary").rename(exe)
            (stage/"script").replace(script)
            restart()
            check(not undo)
        except BaseException as error:
            (stage/"original").replace(script)
            if undo and (stage/"binary").exists(): (stage/"binary").rename(exe)
            if not undo and exe.exists(): exe.rename(stage/"failed")
            if not isinstance(error, RuntimeError) or str(error)=="MacDock did not become ready":
                restart()
            raise

if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rollback",action="store_true")
    install(parser.parse_args().rollback)
