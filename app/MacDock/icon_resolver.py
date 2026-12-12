#!/usr/bin/env python3
"""Dock-owned, blocking-stdin icon worker. No daemon, Qt dependency or disk cache.
Qt supplies the immediate fallback while this worker resolves file-backed icons.
"""
import configparser
import json
import os
from pathlib import Path
import sys
import time

EXTENSIONS=('.svg','.png','.xpm')

def data_roots():
    home=Path.home()
    candidates=[Path(os.environ.get('XDG_DATA_HOME',str(home/'.local/share')))]
    candidates += [Path(p) for p in os.environ.get('XDG_DATA_DIRS','/usr/local/share:/usr/share').split(':') if p and Path(p).is_absolute()]
    candidates += [home/'.local/share/flatpak/exports/share',Path('/var/lib/flatpak/exports/share'),Path('/usr/local/share'),Path('/usr/share')]
    return list(dict.fromkeys(candidates))

def stamp(path):
    try:
        s=path.stat();return (s.st_dev,s.st_ino,s.st_mtime_ns,s.st_ctime_ns,s.st_size)
    except OSError:return None

def ini(path):
    cp=configparser.ConfigParser(interpolation=None,strict=False)
    try:cp.read(path,encoding='utf-8')
    except (OSError,UnicodeError,configparser.Error):pass
    return cp

class Resolver:
    def __init__(self,roots=None,icon_roots=None):
        self.roots=roots if roots is not None else data_roots()
        self.icon_roots=icon_roots if icon_roots is not None else list(dict.fromkeys([Path.home()/'.icons']+[r/'icons' for r in self.roots]))
        self.watched={};self.entries=[];self.themes={};self.cache={};self.deadline=0

    def refresh(self,force=False):
        now=time.monotonic()
        if not force and now<self.deadline:return
        self.deadline=now+2
        watched=list(self.watched) or [r/'applications' for r in self.roots]
        if not force and self.watched and all(stamp(p)==self.watched[p] for p in watched):return
        self.entries=[];self.cache.clear();self.themes.clear();self.watched={}
        seen=set()
        for root in self.roots:
            base=root/'applications';self.watched[base]=stamp(base)
            if not base.is_dir():continue
            for directory,dirs,files in os.walk(base,followlinks=False):
                directory=Path(directory);self.watched[directory]=stamp(directory)
                for name in sorted(files):
                    if not name.endswith('.desktop'):continue
                    path=directory/name;desktop_id=str(path.relative_to(base)).replace(os.sep,'-')[:-8]
                    if desktop_id in seen:continue
                    seen.add(desktop_id);self.watched[path]=stamp(path)
                    cp=ini(path)
                    if not cp.has_section('Desktop Entry'):continue
                    e=cp['Desktop Entry']
                    if e.get('Hidden','false').lower()=='true':continue
                    if e.get('Type')!='Application':continue
                    self.entries.append({'id':desktop_id,'icon':e.get('Icon',''),'name':e.get('Name',''),
                        'startupClass':e.get('StartupWMClass',''),'flatpak':e.get('X-Flatpak',''),'path':str(path)})

    def entry(self,identity):
        # Exact IDs precede case folding; ambiguous class/name aliases never select arbitrarily.
        for candidate in (identity,identity[:-8] if identity.endswith('.desktop') else identity):
            exact=[e for e in self.entries if e['id']==candidate]
            if exact:return exact[0]
        for field in ('id','startupClass','flatpak'):
            found=[e for e in self.entries if e[field] and e[field].casefold()==identity.casefold()]
            if len(found)==1:return found[0]
        return None

    def theme(self,name):
        if name in self.themes:return self.themes[name]
        directories=[];parents=[]
        for root in self.icon_roots:
            index=root/name/'index.theme';self.watched[index]=stamp(index)
            cp=ini(index)
            if cp.has_section('Icon Theme'):
                section=cp['Icon Theme']
                parents += [p.strip() for p in section.get('Inherits','').split(',') if p.strip()]
                for directory in (section.get('Directories','')+','+section.get('ScaledDirectories','')).split(','):
                    directory=directory.strip()
                    if directory and not Path(directory).is_absolute() and '..' not in Path(directory).parts:
                        metadata=cp[directory] if cp.has_section(directory) else {}
                        directories.append((directory,metadata))
        # Export trees often deliberately share /usr/share/icons/hicolor/index.theme.
        if name=='hicolor':
            for size in ('16x16','22x22','24x24','32x32','48x48','64x64','96x96','128x128','256x256','512x512','scalable','symbolic'):
                directories.append((size+'/apps',{'Size':size.split('x')[0] if 'x' in size else '64','Type':'Scalable' if size=='scalable' else 'Fixed'}))
        self.themes[name]=(directories,list(dict.fromkeys(parents)))
        return self.themes[name]

    def themed(self,icon,theme,size,visited):
        if not theme or theme in visited or '/' in theme or theme in ('.','..'):return None
        visited.add(theme);directories,parents=self.theme(theme)
        candidates=[]
        for directory,meta in directories:
            try:
                scale=int(meta.get('Scale',1));nominal=int(meta.get('Size',48))*scale
                kind=meta.get('Type','Threshold')
                lo=int(meta.get('MinSize',nominal//scale))*scale if kind=='Scalable' else nominal-(int(meta.get('Threshold',2))*scale if kind=='Threshold' else 0)
                hi=int(meta.get('MaxSize',nominal//scale))*scale if kind=='Scalable' else nominal+(int(meta.get('Threshold',2))*scale if kind=='Threshold' else 0)
                distance=max(lo-size,size-hi,0)
            except (ValueError,ZeroDivisionError):continue
            for priority,root in enumerate(self.icon_roots):
                folder=root/theme/directory;self.watched[folder]=stamp(folder)
                for extension in EXTENSIONS:
                    path=folder/(icon+extension)
                    if path.is_file():candidates.append((distance,priority,EXTENSIONS.index(extension),path))
        if candidates:return min(candidates,key=lambda x:x[:3])[3]
        for parent in parents:
            if parent=='hicolor':continue # hicolor is searched last, across all parents.
            result=self.themed(icon,parent,size,visited)
            if result:return result
        return None

    def resolve(self,identity,icon='',theme='',size=64):
        self.refresh()
        key=(identity,icon,theme,size);now=time.monotonic();cached=self.cache.get(key)
        if cached and now-cached[0]<10 and (cached[1] is None or stamp(cached[1])==cached[2]):return cached[1]
        entry=self.entry(identity)
        # Winning .desktop (including explicit absolute/user icon) beats an alias' stale icon.
        name=entry['icon'] if entry else icon
        result=None
        if name.startswith('/'):
            path=Path(name)
            if path.suffix.lower() in EXTENSIONS and path.is_file():result=path
        elif name and '/' not in name:
            normalized=name[:-len(Path(name).suffix)] if Path(name).suffix.lower() in EXTENSIONS else name
            result=self.themed(normalized,theme,size,set()) or self.themed(normalized,'hicolor',size,set())
            if result is None:
                for root in self.icon_roots+[r/'pixmaps' for r in self.roots]:
                    self.watched[root]=stamp(root)
                    for ext in EXTENSIONS:
                        path=root/(normalized+ext)
                        if path.is_file():result=path;break
                    if result:break
        if len(self.cache)>=4096:self.cache.pop(next(iter(self.cache)))
        self.cache[key]=(now,result,stamp(result) if result else None)
        return result

def file_uri(path):
    # OSTree/Flatpak exports can deliberately have mtime=0 across updates.
    return path.as_uri()+'?macdock-revision='+'-'.join(map(str,stamp(path) or ()))

def serve():
    resolver=Resolver()
    for line in sys.stdin:
        try:
            request=json.loads(line);theme=request.get('theme','')
            if not theme:
                text=(Path(__file__).parent/'shell.qml').read_text()
                theme=next((x.split('IconTheme ',1)[1].strip() for x in text.splitlines() if x.startswith('//@ pragma IconTheme ')),'hicolor')
            result={}
            for item in request.get('items',[])[:512]:
                path=resolver.resolve(str(item.get('appId','')),str(item.get('icon','')),theme,int(request.get('size',64)))
                result[str(item['key'])]=(file_uri(path)) if path else ''
            print(json.dumps({'generation':request.get('generation'), 'icons':result}),flush=True)
        except (OSError,ValueError,TypeError,KeyError) as error:
            print(json.dumps({'generation':None,'error':str(error)}),flush=True)
if __name__=='__main__':serve()
