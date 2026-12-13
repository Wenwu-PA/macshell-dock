import sys,tempfile,time,unittest,os,json,subprocess,select
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'app/MacDock'))
from icon_resolver import Resolver,data_roots,file_uri,DirectoryEvents
class Icons(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.base=Path(self.tmp.name)
  self.user=self.base/'user';self.system=self.base/'system'
  for p in (self.user,self.system):(p/'applications').mkdir(parents=True)
  self.r=Resolver([self.user,self.system],[self.user/'icons',self.system/'icons'])
 def desktop(self,root,id,icon,extra=''):
  p=root/'applications'/(id+'.desktop');p.write_text('[Desktop Entry]\nType=Application\nName=Sample\nIcon='+icon+'\n'+extra);return p
 def image(self,root,theme,name,extension='.png'):
  path=root/'icons'/theme/'64x64/apps'/(name+extension);path.parent.mkdir(parents=True,exist_ok=True);path.write_bytes(b'icon');return path
 def test_flatpak_paths_without_environment_exports(self):
  with patch.dict(os.environ,{'XDG_DATA_DIRS':'/usr/share'}):
   roots=data_roots();self.assertIn(Path('/var/lib/flatpak/exports/share'),roots);self.assertIn(Path.home()/'.local/share/flatpak/exports/share',roots)
 def test_export_style_hicolor_and_class(self):
  self.desktop(self.system,'io.sample.App','io.sample.App','StartupWMClass=sample-class\nX-Flatpak=io.sample.App\n')
  icon=self.image(self.system,'hicolor','io.sample.App')
  self.assertEqual(self.r.resolve('sample-class',theme='Missing'),icon)
 def test_user_absolute_icon_beats_system_and_theme(self):
  custom=self.base/'custom space #icon.svg';custom.write_text('<svg/>')
  self.desktop(self.user,'App',str(custom));self.desktop(self.system,'App','system')
  self.image(self.system,'hicolor','system');self.assertEqual(self.r.resolve('App'),custom)
 def test_hidden_user_entry_masks_export(self):
  self.desktop(self.user,'App','custom','Hidden=true\n');self.desktop(self.system,'App','system')
  self.r.refresh();self.assertIsNone(self.r.entry('App'))
 def test_theme_inheritance_and_user_priority(self):
  folder=self.user/'icons/Active';folder.mkdir(parents=True);(folder/'index.theme').write_text('[Icon Theme]\nInherits=Parent\n')
  folder=self.system/'icons/Parent';folder.mkdir(parents=True);(folder/'index.theme').write_text('[Icon Theme]\nDirectories=64x64/apps\n[64x64/apps]\nSize=64\nType=Fixed\n')
  parent=self.image(self.system,'Parent','app');self.image(self.system,'hicolor','app')
  self.assertEqual(self.r.resolve('',icon='app',theme='Active'),parent)
 def test_negative_cache_expires_and_file_deletion_invalidates(self):
  self.assertIsNone(self.r.resolve('',icon='new'))
  image=self.image(self.system,'hicolor','new')
  self.r.refresh(force=True);self.assertEqual(self.r.resolve('',icon='new'),image)
  image.unlink();self.assertIsNone(self.r.resolve('',icon='new'))
 def test_ambiguous_classes_and_exact_case(self):
  self.desktop(self.user,'App','a','StartupWMClass=shared\n');self.desktop(self.user,'app','b','StartupWMClass=shared\n')
  self.r.refresh();self.assertEqual(self.r.entry('App')['icon'],'a');self.assertIsNone(self.r.entry('shared'))
 def test_svg_png_xpm_and_symlinks(self):
  for ext in ('.svg','.png','.xpm'):
   path=self.image(self.system,'hicolor','sample'+ext,ext);link=self.base/('link'+ext);link.symlink_to(path)
   self.desktop(self.user,'app'+ext,str(link));self.r.refresh(force=True)
   self.assertEqual(self.r.resolve('app'+ext),link)
 def test_appimage_wine_and_steam_use_desktop_identity(self):
  for id,cls in [('appimage-tool','Tool.AppImage'),('wine-example','Example.exe'),('steam-game-123','steam_app_123')]:
   self.desktop(self.system,id,id,'StartupWMClass='+cls+'\n');path=self.image(self.system,'hicolor',id)
   self.r.refresh(force=True);self.assertEqual(self.r.resolve(cls),path)

 def test_export_replacement_invalidates_qt_url_even_with_zero_mtime(self):
  path=self.image(self.system,'hicolor','replace');os.utime(path,ns=(0,0));first=file_uri(path)
  replacement=path.with_suffix('.tmp');replacement.write_bytes(b'icon');os.utime(replacement,ns=(0,0));replacement.replace(path)
  self.assertNotEqual(first,file_uri(path))
 def test_negative_cache_has_bounded_lifetime_without_rescan(self):
  self.assertIsNone(self.r.resolve('',icon='late'))
  image=self.image(self.system,'hicolor','late')
  with patch('icon_resolver.time.monotonic',return_value=time.monotonic()+11):
   self.assertEqual(self.r.resolve('',icon='late'),image)
 def test_worker_protocol_executes_real_worker_and_encodes_uri(self):
  icon=self.base/'space # Unicode икона.png';icon.write_bytes(b'image')
  request={'generation':7,'theme':'hicolor','items':[{'key':'custom','appId':'not-installed-test','icon':str(icon)}]}
  result=subprocess.run([sys.executable,str(ROOT/'app/MacDock/icon_resolver.py')],input=json.dumps(request)+'\n',text=True,capture_output=True,check=True)
  reply=json.loads(result.stdout);self.assertEqual(reply['generation'],7)
  self.assertTrue(reply['icons']['custom'].startswith(icon.as_uri()+'?macdock-revision='))

 def test_positive_cache_does_not_repeat_theme_search_after_ten_seconds(self):
  image=self.image(self.system,'hicolor','stable')
  with patch('icon_resolver.time.monotonic',return_value=1):
   self.assertEqual(self.r.resolve('',icon='stable'),image)
  with patch('icon_resolver.time.monotonic',return_value=1001),patch.object(self.r,'themed',wraps=self.r.themed) as themed,patch('icon_resolver.os.walk',wraps=os.walk) as walk:
   self.assertEqual(self.r.resolve('',icon='stable'),image)
   self.assertEqual(themed.call_count,0);self.assertEqual(walk.call_count,0)

 def test_positive_cache_invalidates_for_new_higher_priority_icon(self):
  low=self.image(self.system,'hicolor','priority')
  self.assertEqual(self.r.resolve('',icon='priority'),low)
  high=self.image(self.user,'hicolor','priority')
  with patch('icon_resolver.time.monotonic',return_value=time.monotonic()+11):
   self.assertEqual(self.r.resolve('',icon='priority'),high)

 def event_watch(self):
  try:watch=DirectoryEvents()
  except (OSError,AttributeError) as error:self.skipTest(str(error))
  self.addCleanup(watch.close);return watch

 def test_inotify_detects_icon_updates_and_ignores_unrelated_parent_writes(self):
  watch=self.event_watch()
  self.r.resolve('',icon='future')
  watch.sync(self.r);self.assertTrue(watch.complete)
  (self.user/'unrelated.txt').write_text('not an icon/theme change')
  select.select([watch.fd],[],[],.1);self.assertFalse(watch.consume())
  self.image(self.system,'hicolor','future')
  self.assertTrue(select.select([watch.fd],[],[],1)[0]);self.assertTrue(watch.consume())
  self.r.refresh(force=True);self.r.resolve('',icon='future');watch.sync(self.r)
  watch.consume() # Retired-watch IN_IGNORED events must not trigger another refresh.
  self.assertFalse(watch.consume())

 def test_inotify_follows_external_symlink_targets(self):
  external=self.base/'external';external.mkdir();target=external/'actual.png';target.write_bytes(b'old')
  link=self.user/'linked.png';link.symlink_to(target)
  self.r.resolve('no-desktop',icon=str(link))
  watch=self.event_watch();watch.sync(self.r)
  target.write_bytes(b'new')
  self.assertTrue(select.select([watch.fd],[],[],1)[0]);self.assertTrue(watch.consume())

 def test_real_worker_is_idle_and_pushes_change_notification(self):
  watch=self.event_watch() # Skip cleanly where inotify is unsupported.
  icon=self.base/'worker-icon.png';icon.write_bytes(b'old')
  env=dict(os.environ,XDG_DATA_HOME=str(self.user),XDG_DATA_DIRS=str(self.system))
  process=subprocess.Popen([sys.executable,str(ROOT/'app/MacDock/icon_resolver.py')],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,env=env)
  def close():
   if process.poll() is None:process.terminate()
   process.communicate(timeout=5)
  self.addCleanup(close)
  request={'generation':1,'theme':'hicolor','items':[{'key':'image','appId':'not-installed-event-fixture','icon':str(icon)}]}
  def send():process.stdin.write((json.dumps(request)+'\n').encode());process.stdin.flush()
  def receive():
   self.assertTrue(select.select([process.stdout],[],[],4)[0]);return json.loads(process.stdout.readline())
  send();first=receive();self.assertEqual(first['generation'],1)
  self.assertFalse(select.select([process.stdout],[],[],.3)[0])
  icon.write_bytes(b'updated')
  self.assertEqual(receive(),{'changed':True})
  request['generation']=2;send();second=receive()
  self.assertNotEqual(first['icons']['image'],second['icons']['image'])
  self.assertFalse(select.select([process.stdout],[],[],.3)[0])
  process.stdin.close();process.stdin=None
  self.assertEqual(process.wait(timeout=4),0)
