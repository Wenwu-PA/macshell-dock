"""Measure the MacDock service and its helpers, excluding unrelated GUI applications."""
from pathlib import Path
import subprocess,time,os,sys
def pid():
    return int(subprocess.check_output(["systemctl","--user","show","macdock.service","-p","MainPID","--value"]))
def sample(i):
    path=Path(f"/proc/{i}")
    fields=(path/"stat").read_text().rsplit(")",1)[1].split()
    maps={l.split(":")[0]:int(l.split()[1])/1024 for l in (path/"smaps_rollup").read_text().splitlines() if l.startswith(("Rss:","Pss:"))}
    return [int(fields[21])*os.sysconf("SC_PAGE_SIZE")/2**20,maps["Rss"],maps["Pss"],int(fields[11])+int(fields[12])]
main=pid()
children=Path(f"/proc/{main}/task/{main}/children").read_text().split()
ids=[main]+[int(i) for i in children if Path(f"/proc/{i}/comm").read_text().strip() in {"macdock-icons","inotifywait"}]
records=[]
start=time.monotonic()
for n in range(int(sys.argv[1])+1):
    if n:time.sleep(1)
    records.append([sample(i) for i in ids])
elapsed=time.monotonic()-start
assert main==pid()
print("PID name psRSS smapsRSS PSS CPU%")
for k,i in enumerate(ids):
    mean=[sum(row[k][j] for row in records)/len(records) for j in range(3)]
    cpu=100*(records[-1][k][-1]-records[0][k][-1])/os.sysconf("SC_CLK_TCK")/elapsed
    print(i,Path(f"/proc/{i}/comm").read_text().strip(),*(round(x,2) for x in mean),round(cpu,2))
