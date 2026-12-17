"""Check settings reload against real Wayland layer geometry using temporary files."""
from pathlib import Path
import tempfile,shutil,os,subprocess,sys,json,time
base=Path(sys.argv[1]).resolve()
with tempfile.TemporaryDirectory() as tmp:
    cfg=Path(tmp)/"macdock"
    cfg.mkdir()
    for f in ["settings.json","pinned.json"]:
        shutil.copy2(Path.home()/".config/macdock"/f,cfg/f)
    file=cfg/"settings.json"
    initial=json.loads(file.read_text())
    monitors=json.loads(subprocess.check_output(["hyprctl","-j","monitors"]))
    names={m["name"] for m in monitors}
    env=dict(os.environ,XDG_CONFIG_HOME=tmp,DOCK_SECONDS="20")
    with subprocess.Popen(["bash",base/"launch.sh","--test"],env=env) as proc:
        def check(want,**fields):
            data=dict(initial,**fields)
            staging=cfg/"tmp"
            staging.write_text(json.dumps(data))
            staging.replace(file)
            for _ in range(25):
                time.sleep(.1)
                layers=json.loads(subprocess.check_output(["hyprctl","-j","layers"]))
                active={name:w["h"] for name,m in layers.items() for level in m["levels"].values() for w in level if w.get("pid")==proc.pid}
                if set(active)==want and proc.poll() is None:
                    print("Outputs",active,flush=True)
                    return active
            raise RuntimeError((active,want,proc.poll()))
        try:
            time.sleep(2.8)
            check(names,monitor="",runtimeMonitor="",outputSettings={})
            for name in sorted(names):
                a=check({name},monitor=name,runtimeMonitor=name,outputSettings={})
                time.sleep(.5)
                b=check({name},monitor=name,runtimeMonitor=name,outputSettings={},iconSize=initial["iconSize"]+7)
                time.sleep(.5)
                c=check({name},monitor=name,runtimeMonitor=name,outputSettings={},iconSize=initial["iconSize"]+7)
                assert a!=c,(a,c)
                check(names,monitor="",runtimeMonitor="",outputSettings={})
        finally: proc.terminate()
