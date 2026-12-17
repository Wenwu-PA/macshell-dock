"""Profile a click-through copy of the installed dock, with private settings."""
import json, os, shutil, subprocess, sys, tempfile, time
from pathlib import Path
src=Path.home()/".config/quickshell/MacDock"
binary=Path(sys.argv[1]).resolve()

def sample(pid):
    path=Path(f"/proc/{pid}")
    stat=(path/"stat").read_text().rsplit(")",1)[1].split()
    mem={l.split(":")[0]:int(l.split()[1])/1024 for l in (path/"smaps_rollup").read_text().splitlines() if l.startswith(("Rss:","Pss:"))}
    return [int(stat[21])*os.sysconf("SC_PAGE_SIZE")/2**20,mem["Rss"],mem["Pss"],int(stat[11])+int(stat[12])]

def report(pid):
    children=Path(f"/proc/{pid}/task/{pid}/children").read_text().split()
    data=[sample(pid)]+[sample(child) for child in children if Path(f"/proc/{child}/comm").exists()]
    print("psRSS RSS PSS ticks",[[round(n,1) for n in row] for row in data],flush=True)

failed=False
reference={}
for mode in sys.argv[2:]:
    if mode.isdigit():
        report(int(mode))
        continue
    with tempfile.TemporaryDirectory() as tmp:
        base=Path(tmp)
        app=base/"MacDock"
        shutil.copytree(src,app)
        cfg=base/"config/macdock"
        cfg.mkdir(parents=True)
        for f in ("settings.json","pinned.json"):shutil.copy2(Path.home()/".config/macdock"/f,cfg)
        dock=app/"MacDock.qml"
        text=dock.read_text().replace('WlrLayershell.namespace: "macdock"','WlrLayershell.namespace: "macdock-benchmark"').replace("mask: Region { item: maskItem }","mask: Region {}").replace('exclusiveZone: root.reserveSpace','exclusiveZone: false && root.reserveSpace')
        if mode!="original":
            text=text.replace('command: ["python3", decodeURIComponent(Qt.resolvedUrl("icon_resolver.py").toString().replace("file://", ""))]',"command: "+json.dumps([str(binary),str(app/"shell.qml")]))
        if os.getenv("COMPARE_DOCK"):
            text=text.replace("id: ui\n", """id: ui
                Timer {
                    running: true
                    interval: 3800
                    onTriggered: ui.grabToImage(result => result.saveToFile("DIR/rest.png"))
                }
                Timer {
                    running: true
                    interval: 4600
                    onTriggered: { ui.mx=ui.width/2; ui.strength=1 }
                }
                Timer {
                    running: true
                    interval: 6800
                    onTriggered: ui.grabToImage(result => result.saveToFile("DIR/zoom.png"))
                }
                """.replace("DIR",tmp)).replace("readonly property bool tucked: wantsHide", "readonly property bool tucked: false && wantsHide")
        dock.write_text(text)
        env=dict(os.environ,XDG_CONFIG_HOME=str(cfg.parent),MACDOCK_PYTHON_ICONS="1")
        if mode=="basic":env["QSG_RENDER_LOOP"]="basic"
        print(mode,flush=True)
        with (base/"qs.log").open("w") as log,subprocess.Popen(["qs","-p",app],env=env,stdout=log,stderr=log) as proc:
            try:
                time.sleep(5)
                ready=subprocess.run(["qs","-p",app,"ipc","call","health","ready"],env=env,capture_output=True,text=True,timeout=4)
                if ready.returncode or not json.loads(ready.stdout)["ready"]:
                    print((base/"qs.log").read_text()[-700:]);raise RuntimeError("Not ready")
                print(ready.stdout.strip(),flush=True)
                report(proc.pid)
                if os.getenv("COMPARE_DOCK"):
                    from PIL import Image,ImageChops
                    time.sleep(3)
                    for key in ("rest","zoom"):
                        with Image.open(base/(key+".png")) as img:
                            frame=img.convert("RGBA")
                        if not frame.getbbox(): raise RuntimeError("Empty frame")
                        if key not in reference: reference[key]=frame
                        else:
                            diff=ImageChops.difference(reference[key],frame)
                            print(key,frame.size,frame.getbbox(),diff.getbbox(alpha_only=False),flush=True)
                            if diff.getbbox(alpha_only=False):
                                print("max",diff.getextrema(),"pixels",sum(1 for p in diff.get_flattened_data() if any(p)),flush=True)
                                failed=True
                else:
                    time.sleep(8)
                    report(proc.pid)
            finally:proc.terminate()
if failed: raise SystemExit("Dock pixels differ")
