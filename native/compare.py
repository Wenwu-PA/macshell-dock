"""Check the C++ helper against the installed icon worker without touching the dock."""
import json, os, subprocess, sys, tempfile, select
from pathlib import Path
from time import monotonic

binary=Path(sys.argv[1]).resolve()
source=Path(sys.argv[2]).resolve()
sys.path.insert(0,str(source))
from icon_resolver import Resolver

def answer(proc):
    if not select.select([proc.stdout],[],[],25)[0]:
        raise TimeoutError("No icon response")
    return json.loads(proc.stdout.readline())

def send(proc, items, theme="", size=111):
    msg=dict(generation=7,items=items,theme=theme,size=size)
    proc.stdin.write(json.dumps(msg)+"\n")
    proc.stdin.flush()
    reply=answer(proc)
    assert reply["generation"]==7
    return reply["icons"]

def close(proc):
    proc.stdin.close()
    assert proc.wait(timeout=5)==0

r=Resolver()
r.refresh()
items=[dict(key=e["id"],appId=e["id"],icon=e["icon"]) for e in r.entries]
print("Desktop entries:",len(items),flush=True)
original=subprocess.Popen([sys.executable,source/"icon_resolver.py"],env=dict(os.environ,MACDOCK_PYTHON_ICONS="1"),stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True)
native=subprocess.Popen([binary,source/"shell.qml"],stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True)
try:
    for start in range(0,len(items),512):
        batch=items[start:start+512]
        results=[]
        for proc in (native,original):
            t=monotonic()
            results.append(send(proc,batch))
            print(proc.pid,round(monotonic()-t,3),[line for line in Path(f"/proc/{proc.pid}/smaps_rollup").read_text().splitlines() if line.startswith(("Rss:","Pss:"))],flush=True)
        a,b=results
        diff=[k for k in a.keys()|b.keys() if a.get(k)!=b.get(k)]
        print("Different:",len(diff),flush=True)
        if diff:
            print([(a.get(k,"").split("?")[0],b.get(k,"").split("?")[0]) for k in diff[:3]])
            raise SystemExit(1)
finally:
    close(native)
    close(original)
