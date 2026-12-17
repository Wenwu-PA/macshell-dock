from pathlib import Path
import tempfile,shutil,os,subprocess,sys,json,time
base=Path(sys.argv[1]).resolve()
with tempfile.TemporaryDirectory() as tmp:
    cfg=Path(tmp)/"macdock"
    cfg.mkdir()
    for f in ["settings.json","pinned.json"]:
        shutil.copy2(Path.home()/".config/macdock"/f,cfg/f)
    env=dict(os.environ,XDG_CONFIG_HOME=tmp,QT_FORCE_STDERR_LOGGING="1")
    env["DOCK_SECONDS"]=os.getenv("DOCK_SECONDS","1")
    if os.getenv("SHOW_THUMBS"):
        data=json.loads((cfg/"settings.json").read_text())
        data.update(showThumbs=True,hideMode="never",windowCapture=True)
        (cfg/"settings.json").write_text(json.dumps(data))
    if "--exercise" in sys.argv:
        env["MACDOCK_TEST_PROFILE"]="1"
        data=json.loads((cfg/"settings.json").read_text())
        data.update(hideMode="never",showThumbs=False,outputSettings={})
        (cfg/"settings.json").write_text(json.dumps(data))
        before=(cfg/"pinned.json").read_bytes()
    with subprocess.Popen(["bash",base/"launch.sh","--exercise" if "--exercise" in sys.argv else "--test"],env=env) as proc:
        time.sleep(3)
        if proc.poll() is None:
            layers=json.loads(subprocess.check_output(["hyprctl","-j","layers"]))
            print([(name,w["w"],w["h"]) for name,output in layers.items() for level in output["levels"].values() for w in level if w.get("pid")==proc.pid])
            for i in [proc.pid,*Path(f"/proc/{proc.pid}/task/{proc.pid}/children").read_text().split()]:
                print(i,Path(f"/proc/{i}/comm").read_text().strip(),[s for s in Path(f"/proc/{i}/smaps_rollup").read_text().splitlines() if s.startswith(("Rss:","Pss:"))])
        code=proc.wait(timeout=int(env["DOCK_SECONDS"])+12)
        print("exit",code)
        if not code and "--exercise" in sys.argv: assert json.loads(before)!=json.loads((cfg/"pinned.json").read_bytes())
        sys.exit(code)
