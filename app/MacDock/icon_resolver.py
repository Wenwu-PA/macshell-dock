#!/usr/bin/env python3
"""Dock-owned, blocking-stdin icon worker. No daemon, Qt dependency or disk cache.
Qt supplies the immediate fallback while this worker resolves file-backed icons.
"""
import configparser
import ctypes
import select
import struct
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
        # Positive hits live until metadata changes, not until a periodic TTL.
        if cached and ((cached[1] is None and now-cached[0]<10) or (cached[1] is not None and stamp(cached[1])==cached[2])):return cached[1]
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

class DirectoryEvents:
    """One inotify fd in the existing worker; no thread, daemon or subprocess."""
    MASK=0x00000004|0x00000008|0x00000040|0x00000080|0x00000100|0x00000200|0x00000400|0x00000800
    def __init__(self):
        self.lib=ctypes.CDLL(None,use_errno=True)
        self.lib.inotify_init1.argtypes=[ctypes.c_int]
        self.lib.inotify_add_watch.argtypes=[ctypes.c_int,ctypes.c_char_p,ctypes.c_uint32]
        self.lib.inotify_rm_watch.argtypes=[ctypes.c_int,ctypes.c_int]
        self.fd=self.lib.inotify_init1(os.O_NONBLOCK|os.O_CLOEXEC)
        if self.fd<0:raise OSError(ctypes.get_errno(),'inotify_init1')
        self.watches={};self.interests={};self.complete=True

    def sync(self,resolver):
        wanted={}
        paths=set(resolver.watched)
        paths.update(r/'applications' for r in resolver.roots)
        for _,path,_ in resolver.cache.values():
            if path is not None:
                paths.add(path)
                try:paths.add(path.resolve(strict=True))
                except OSError:pass
        for path in paths:
            parent=path
            while not parent.is_dir() and parent!=parent.parent:parent=parent.parent
            anchor=parent
            parent=parent.resolve()
            if path.is_dir():names=None
            else:
                # Watch only the first missing component, not unrelated HOME writes.
                try:names={path.relative_to(anchor).parts[0]}
                except (ValueError,IndexError):names={path.name}
            if parent not in wanted:wanted[parent]=names
            elif wanted[parent] is not None:
                if names is None:wanted[parent]=None
                else:wanted[parent].update(names)
        complete=True
        for parent in wanted:
            identity=stamp(parent)
            if identity is None:complete=False;continue
            if parent in self.watches and self.watches[parent][1]==identity[:2]:continue
            wd=self.lib.inotify_add_watch(self.fd,os.fsencode(parent),self.MASK)
            if wd<0:complete=False;continue
            self.watches[parent]=(wd,identity[:2])
        for parent in set(self.watches)-set(wanted):
            wd,_=self.watches.pop(parent);self.lib.inotify_rm_watch(self.fd,wd)
        self.interests=wanted;self.complete=complete

    def consume(self):
        changed=False
        while True:
            try:data=os.read(self.fd,65536)
            except BlockingIOError:break
            offset=0
            while offset<len(data):
                wd,mask,_,size=struct.unpack_from('iIII',data,offset)
                name=os.fsdecode(data[offset+16:offset+16+size].split(b'\0',1)[0]);offset+=16+size
                if mask&0x00008000: # IN_IGNORED: a retired/deleted watch, not a new edit
                    for parent,item in list(self.watches.items()):
                        if item[0]==wd:del self.watches[parent]
                    continue
                if mask&0x00004000:changed=True;continue # Queue overflow: rebuild safely.
                for parent,(watch,_) in self.watches.items():
                    if watch==wd and (not name or self.interests.get(parent) is None or name in self.interests[parent]):
                        changed=True;break
        return changed

    def close(self):os.close(self.fd)


def serve():
    resolver=Resolver();watch=None
    try:watch=DirectoryEvents()
    except (OSError,AttributeError) as error:
        print('[macdock-icons] inotify unavailable; using 10s metadata fallback: '+str(error),file=sys.stderr,flush=True)
    buffer=b'';dirty=False;notified=False;deadline=None;warned=False
    try:
        while True:
            fallback=watch is None or not watch.complete
            timeout=max(0,deadline-time.monotonic()) if deadline is not None else (10 if fallback and not notified else None)
            ready,_,_=select.select([sys.stdin.fileno()]+([watch.fd] if watch else []),[],[],timeout)
            if watch and watch.fd in ready and watch.consume():
                dirty=True
                if not notified:deadline=time.monotonic()+.15
            if sys.stdin.fileno() in ready:
                chunk=os.read(sys.stdin.fileno(),65536)
                if not chunk:return
                buffer+=chunk
                while b'\n' in buffer:
                    line,buffer=buffer.split(b'\n',1)
                    try:
                        request=json.loads(line);theme=request.get('theme','')
                        if not theme:
                            text=(Path(__file__).parent/'shell.qml').read_text()
                            theme=next((x.split('IconTheme ',1)[1].strip() for x in text.splitlines() if x.startswith('//@ pragma IconTheme ')),'hicolor')
                        resolver.refresh(force=dirty);dirty=False;notified=False;deadline=None
                        result={}
                        for item in request.get('items',[])[:512]:
                            path=resolver.resolve(str(item.get('appId','')),str(item.get('icon','')),theme,int(request.get('size',64)))
                            result[str(item['key'])]=file_uri(path) if path else ''
                        if watch:
                            watch.sync(resolver)
                            # Close the initial scan/watch-registration race without idle polling.
                            if any(stamp(p)!=value for p,value in resolver.watched.items()):
                                dirty=True;deadline=time.monotonic()+.15
                            if not watch.complete and not warned:
                                print('[macdock-icons] incomplete inotify coverage; using 10s metadata fallback',file=sys.stderr,flush=True);warned=True
                        print(json.dumps({'generation':request.get('generation'), 'icons':result}),flush=True)
                    except (OSError,ValueError,TypeError,KeyError) as error:
                        print(json.dumps({'generation':None,'error':str(error)}),flush=True)
            if not notified and ((deadline is not None and time.monotonic()>=deadline) or (not ready and fallback)):
                print(json.dumps({'changed':True}),flush=True);notified=True;deadline=None
    finally:
        if watch:watch.close()
if __name__=='__main__':serve()
