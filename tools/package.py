#!/usr/bin/env python3
"""Build a self-contained source/application archive, without downloading anything."""
import hashlib
from pathlib import Path
import tarfile
import tomllib
ROOT = Path(__file__).resolve().parents[1]
version = tomllib.loads((ROOT/'noctalia/plugin/plugin.toml').read_text())['version']
prefix = 'macdock-' + version
out = ROOT / 'dist' / (prefix + '.tar.gz')
out.parent.mkdir(exist_ok=True)
def clean(info):
    if Path(info.name).name in ('experimental_backend.py','check_widget_luau.py'):
        return None
    if '__pycache__' in Path(info.name).parts or info.name.endswith('.pyc'):
        return None
    info.uid = info.gid = 0
    info.uname = info.gname = ''
    return info
with tarfile.open(out, 'w:gz') as archive:
    for name in ('app', 'tools', 'tests', 'noctalia', 'bridge', 'README.md', 'README.ru.md', 'CHANGELOG.md', 'NOTICE', 'LICENSE', 'sources.lock.json', 'install.sh', 'uninstall.sh', 'run.sh', 'Makefile'):
        archive.add(ROOT / name, arcname=prefix+'/' + name, filter=clean)
    for name in ('CONFIGURATION.md','TROUBLESHOOTING.md','RELEASE-v'+version+'.md','ICON-RESOLUTION.md','NOCTALIA-5.7-COMPATIBILITY.md','PERFORMANCE-0.1.4.md'):
        archive.add(ROOT/'docs'/name, arcname=prefix+'/docs/'+name, filter=clean)
checksum = hashlib.sha256(out.read_bytes()).hexdigest()
(out.parent / (out.name + '.sha256')).write_text(checksum + '  ' + out.name + '\n')
print(out)
print('SHA256 ' + checksum)
