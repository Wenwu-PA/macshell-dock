import os,json,subprocess,sys,tempfile,select
from pathlib import Path
with tempfile.TemporaryDirectory() as temp:
    root=Path(temp)
    apps=root/"applications"
    apps.mkdir()
    icons=root/"icons/Example/64x64/apps"
    icons.mkdir(parents=True)
    (root/"icons/Example/index.theme").write_text("[Icon Theme]\nDirectories=64x64/apps\n[64x64/apps]\nSize=64\n")
    (apps/"Demo.desktop").write_text("[Desktop Entry]\nType=Application\nStartupWMClass=demo-window\nIcon=demo\n")
    p=icons/"demo.png"
    p.write_bytes(b"a")
    env=dict(os.environ,HOME=temp,XDG_DATA_HOME=temp,XDG_DATA_DIRS=temp)
    with subprocess.Popen([sys.argv[1]],stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True,env=env) as proc:
        def read():
            assert select.select([proc.stdout],[],[],4)[0]
            return json.loads(proc.stdout.readline())
        def ask():
            proc.stdin.write(json.dumps(dict(generation=1,theme="Example",items=[dict(key="demo",appId="demo-window")]))+"\n")
            proc.stdin.flush()
            return read()["icons"]["demo"]
        try:
            a=ask()
            assert a.startswith(p.as_uri()+"?macdock-revision=")
            replacement=root/"new.png"
            replacement.write_bytes(b"b")
            replacement.replace(p)
            assert read()=={"changed":True}
            b=ask()
            assert b and b!=a
            p.unlink()
            assert read()=={"changed":True}
            assert not ask()
            p.write_bytes(b"c")
            assert read()=={"changed":True}
            assert ask()
            print("Icon updates OK")
        finally:proc.stdin.close()
