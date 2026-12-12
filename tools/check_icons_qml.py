#!/usr/bin/env python3
"""Exercise the real icon worker and Qt Image offscreen, without starting a Dock."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('app_id')
parser.add_argument('--theme', default='hicolor')
parser.add_argument('--without-user-desktop', action='store_true', help='Isolate XDG_DATA_HOME in this test process; do not remove user overrides')
args = parser.parse_args()
with tempfile.TemporaryDirectory(prefix='md-icon-') as tmp:
    directory = Path(tmp)
    runtime = directory / 'runtime'
    runtime.mkdir(mode=0o700)
    request = json.dumps({'generation':1,'theme':args.theme,'size':64,'items':[{'key':'probe','appId':args.app_id}]}, ensure_ascii=False)
    qml = '''import QtQuick
import Quickshell
import Quickshell.Io
ShellRoot {
 Image {
  id: image
  onStatusChanged: {
   if (status === Image.Ready) { console.log("MACDOCK_ICON_READY", source); Qt.quit(); }
   else if (status === Image.Error) { console.error("MACDOCK_ICON_ERROR", source); Qt.quit(); }
  }
 }
 Process {
  command: ["python3", __WORKER__]; running: true; stdinEnabled: true
  onStarted: write(__REQUEST__ + "\\n")
  stdout: SplitParser { onRead: data => {
   var result = JSON.parse(data);
   if (!result.icons || !result.icons.probe) { console.error("MACDOCK_ICON_MISSING"); Qt.quit(); return; }
   image.source = result.icons.probe;
  } }
 }
 Timer { interval: 10000; running: true; onTriggered: { console.error("MACDOCK_ICON_TIMEOUT"); Qt.quit(); } }
}
'''.replace('__WORKER__', json.dumps(str(ROOT / 'app/MacDock/icon_resolver.py'), ensure_ascii=False)).replace('__REQUEST__', json.dumps(request, ensure_ascii=False))
    (directory / 'shell.qml').write_text(qml)
    env = dict(os.environ, QT_QPA_PLATFORM='offscreen', QT_QPA_PLATFORMTHEME='none', XDG_RUNTIME_DIR=str(runtime))
    env.pop('DISPLAY', None)
    env.pop('WAYLAND_DISPLAY', None)
    if args.without_user_desktop:
        env['XDG_DATA_HOME'] = str(directory / 'data')
    result = subprocess.run(['qs','-p',str(directory)], env=env, text=True, capture_output=True, timeout=15)
    output = result.stdout + result.stderr
    print(output, end='')
    raise SystemExit(0 if result.returncode == 0 and 'qml: MACDOCK_ICON_READY' in output else 1)
