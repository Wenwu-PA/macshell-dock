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
for mode in ("original","panel"):
    with tempfile.TemporaryDirectory() as tmp:
        base=Path(tmp)
        app=base/"MacDock"
        shutil.copytree(src if mode=="original" else binary,app)
        cfg=base/"config/macdock"
        cfg.mkdir(parents=True)
        for f in ("settings.json","pinned.json"):shutil.copy2(Path.home()/".config/macdock"/f,cfg)
        settings=cfg/"settings.json"
        settings.write_text(json.dumps(dict(json.loads(settings.read_text()),layerMode="overlay")))
        dock=app/"MacDock.qml"
        text=dock.read_text().replace('WlrLayershell.namespace: "macdock"','WlrLayershell.namespace: "macdock-benchmark"').replace("mask: Region { item: maskItem }","mask: Region {}").replace('exclusiveZone: root.reserveSpace','exclusiveZone: false && root.reserveSpace')
        text=text.replace("id: ui\n", """id: ui
                Timer {
                    running: true
                    interval: 2800
                    onTriggered: ui.grabToImage(result => result.saveToFile("DIR/rest.png") && console.log("REST_SAVED"))
                }
                Timer {
                    running: true
                    interval: 3450
                    onTriggered: { ui.mx=ui.width/2; ui.strength=1 }
                }
                Timer {
                    running: true
                    interval: 5650
                    onTriggered: ui.grabToImage(result => result.saveToFile("DIR/zoom.png") && console.log("ZOOM_SAVED"))
                }
                """.replace("DIR",tmp)).replace("readonly property bool tucked: wantsHide", "readonly property bool tucked: false && wantsHide")
        dock.write_text(text)
        env=dict(os.environ,XDG_CONFIG_HOME=str(cfg.parent),MACDOCK_PYTHON_ICONS="1",QT_FORCE_STDERR_LOGGING="1")
        print(mode,flush=True)
        with (base/"qs.log").open("w") as log,subprocess.Popen((["qs","-p",app] if mode=="original" else ["bash",app/"launch.sh","--compare"]),env=env,stdout=log,stderr=log) as proc:
            try:
                time.sleep(5)
                if proc.poll() is not None:
                    print((base/"qs.log").read_text()[-950:]);raise RuntimeError("Not ready")
                if mode=="panel": print((base/"qs.log").read_text()[-850:])
                report(proc.pid)
                from PIL import Image,ImageChops
                deadline=time.monotonic()+10
                while not all(m in (base/"qs.log").read_text() for m in ("REST_SAVED","ZOOM_SAVED")):
                    if proc.poll() is not None or time.monotonic()>deadline:
                        print((base/"qs.log").read_text()[-950:])
                        raise RuntimeError("Missing card capture")
                    time.sleep(.1)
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
            finally:proc.terminate()
if failed: raise SystemExit("Dock pixels differ")
