"""Use an isolated session bus and a private profile to exercise real control requests."""
import json, os, shutil, subprocess, sys, tempfile, time
from pathlib import Path
base=Path(sys.argv[1]).resolve()
if "--private" not in sys.argv:
    sys.exit(subprocess.call(["dbus-run-session","--",sys.executable,__file__,str(base),"--private"]))
with tempfile.TemporaryDirectory() as tmp:
    cfg=Path(tmp)/"macdock"
    cfg.mkdir()
    for f in ["settings.json","pinned.json"]:
        shutil.copy2(Path.home()/".config/macdock"/f,cfg/f)
    bindir=Path(tmp)/"bin"
    bindir.mkdir()
    stub=bindir/"noctalia"
    stub.write_text('#!/bin/sh\necho "$@" > "$XDG_CONFIG_HOME/action"\n')
    stub.chmod(0o755)
    env=dict(os.environ,XDG_CONFIG_HOME=tmp,QT_FORCE_STDERR_LOGGING="1",PATH=str(bindir)+":"+os.environ["PATH"],MACDOCK_IPC_TEST="1")
    cmd=["bash",str(base/"launch.sh")]
    with subprocess.Popen(cmd,env=env) as proc:
        try:
            time.sleep(2.6)
            def call(*args):
                return subprocess.check_output(cmd+list(args),env=env,text=True,timeout=4)
            health=json.loads(call("status"))
            assert health["ready"] and health["items"]>0,health
            call("settings")
            time.sleep(.45)
            assert (Path(tmp)/"action").read_text().strip()=="msg panel-toggle wenwu/macdock:control"
            call("capture","false")
            time.sleep(.6)
            call("stop")
            assert proc.wait(timeout=4)==0
            print("Status, settings routing, capture switch and shutdown OK")
        finally:
            if proc.poll() is None:proc.terminate()
