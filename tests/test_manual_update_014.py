"""Focused tests for the terminal wrapper. No service/session modifications."""
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('manual_update_014',ROOT/'tools/manual_update_014.py')
m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)


class ManualUpdate(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.base=Path(self.tmp.name)

    def target_fixture(self):
        targets={key:self.base/'installed'/key for key in ('dock','plugin','settings','pins','owner','unit','launcher','nadare')}
        targets['dock'].mkdir(parents=True);(targets['dock']/'version').write_text('old Dock')
        targets['plugin'].mkdir();(targets['plugin']/'version').write_text('old plugin')
        for key in ('owner','unit','launcher','nadare'): targets[key].write_text('old '+key)
        targets['settings'].write_text('{"iconSize":52,"dockStyle":"native"}')
        targets['pins'].write_text('["org.telegram.desktop"]\n')
        return targets

    def backup_fixture(self,targets):
        backup=self.base/'backup';backup.mkdir()
        for key,target in targets.items():
            if target.is_dir():shutil.copytree(target,backup/key)
            else:shutil.copy2(target,backup/key)
        m.write_json(backup/'receipt.json',{'paths':{k:str(v) for k,v in targets.items()},
            'present':{k:True for k in targets},'nadare_retired':True,'status':'installing'})
        return backup

    def simulated_run(self,args,**kwargs):
        return subprocess.CompletedProcess(args,1 if list(args)==m.HEALTH else 0,'','')

    def test_only_main_icon_line_is_ignored(self):
        first=b'[Desktop Entry]\nName=App\nIcon=original\n[Desktop Action Other]\nIcon=other\n'
        second=first.replace(b'Icon=original',b'Icon=/custom icon.png')
        self.assertEqual(m.desktop_body(first)[0],m.desktop_body(second)[0])
        self.assertNotEqual(m.desktop_body(first)[0],m.desktop_body(second.replace(b'Icon=other',b'Icon=changed'))[0])
        with self.assertRaises(RuntimeError):m.desktop_body(b'[Desktop Entry]\nIcon=a\nIcon=b\n')

    def test_nadare_plan_accepts_only_known_workaround(self):
        home=self.base/'home';share=home/'.local/share'
        exported=share/'flatpak/exports/share/applications'/(m.APP_ID+'.desktop')
        exported.parent.mkdir(parents=True)
        original='[Desktop Entry]\nName=App\nIcon='+m.APP_ID+'\nExec=flatpak run example\n'
        exported.write_text(original)
        target=share/'applications'/(m.APP_ID+'.desktop');target.parent.mkdir()
        known=share/'icons'/(m.APP_ID+'.png')
        target.write_text(original.replace('Icon='+m.APP_ID,'Icon='+str(known)))
        with patch.object(m.Path,'home',return_value=home),patch.dict(os.environ,{'XDG_DATA_HOME':str(share)}):
            self.assertEqual(m.nadare_plan(target,{} )['exported'],str(exported))
            with self.assertRaisesRegex(RuntimeError,'explicit custom icon'):
                m.nadare_plan(target,{'iconOverrides':{m.APP_ID:'/custom.svg'}})
            target.write_text(target.read_text().replace('Name=App','Name=User name'))
            with self.assertRaisesRegex(RuntimeError,'not the known Icon-only'):m.nadare_plan(target,{})

    def test_preferences_and_pin_contents_are_verified(self):
        old={'iconSize':64,'monitor':'DP-1','automatic':False,'iconOverrides':{'app':'/custom.png'}}
        new=dict(old,dockStyle='native',runtimeMonitor='DP-1')
        m.verify_preserved(old,new,b'["app"]',b'["app"]')
        with self.assertRaisesRegex(RuntimeError,'iconSize'):
            m.verify_preserved(old,dict(new,iconSize=52),b'[]',b'[]')
        with self.assertRaisesRegex(RuntimeError,'pinned.json'):
            m.verify_preserved(old,new,b'["app"]',b'[]')

    def test_complete_rollback_restores_dock_plugin_json_and_override(self):
        targets=self.target_fixture();backup=self.backup_fixture(targets)
        (targets['dock']/'version').write_text('new Dock');(targets['plugin']/'version').write_text('new plugin')
        targets['settings'].write_text('{}');targets['pins'].write_text('[]');targets['nadare'].unlink()
        with patch.object(m,'run',side_effect=self.simulated_run),patch.object(m,'ready',return_value={'ready':True}):
            m.rollback(backup,targets)
        self.assertEqual((targets['dock']/'version').read_text(),'old Dock')
        self.assertEqual((targets['plugin']/'version').read_text(),'old plugin')
        self.assertEqual(targets['settings'].read_bytes(),(backup/'settings').read_bytes())
        self.assertEqual(targets['pins'].read_bytes(),(backup/'pins').read_bytes())
        self.assertEqual(targets['nadare'].read_text(),'old nadare')
        self.assertEqual(json.loads((backup/'receipt.json').read_text())['status'],'rolled_back')

    def test_rollback_keeps_new_external_desktop_edits(self):
        targets=self.target_fixture();backup=self.backup_fixture(targets)
        targets['nadare'].write_text('new user edit')
        with patch.object(m,'run',side_effect=self.simulated_run),patch.object(m,'ready',return_value={'ready':True}):
            with self.assertRaisesRegex(RuntimeError,'changed externally'):m.rollback(backup,targets)
        self.assertEqual(targets['nadare'].read_text(),'new user edit')
        self.assertEqual((backup/'nadare').read_text(),'old nadare')

    def test_stop_failure_prevents_replacing_running_files(self):
        targets=self.target_fixture();backup=self.backup_fixture(targets)
        (targets['dock']/'version').write_text('new Dock')
        def run(args,**kwargs):
            if 'stop' in args:raise RuntimeError('stop failed')
            return self.simulated_run(args,**kwargs)
        with patch.object(m,'run',side_effect=run):
            with self.assertRaisesRegex(RuntimeError,'stop failed'):m.rollback(backup,targets)
        self.assertEqual((targets['dock']/'version').read_text(),'new Dock')

    def test_post_install_error_triggers_outer_rollback(self):
        targets=self.target_fixture();state=self.base/'state';state.mkdir()
        def run(args,**kwargs):
            if '--plugin-update' in args:
                (targets['dock']/'version').write_text('new Dock')
                (targets['plugin']/'version').write_text('new plugin')
                for key in ('dock','plugin'):
                    shutil.copy2(ROOT/'app/MacDock/icon_resolver.py',targets[key]/'icon_resolver.py')
            return self.simulated_run(args,**kwargs)
        env={'WAYLAND_DISPLAY':'test','XDG_RUNTIME_DIR':str(self.base),'HYPRLAND_INSTANCE_SIGNATURE':'test'}
        with patch.dict(os.environ,env),patch.object(m,'run',side_effect=run),patch.object(m,'plugin_enabled',return_value=True),patch.object(m,'service_info',return_value={}),patch.object(m,'ready',return_value={}),patch.object(m,'one_instance'),patch.object(m,'nadare_plan',return_value=None),patch.object(m,'sample_resources',return_value={'seconds':20}),patch.object(m,'check_logs',side_effect=RuntimeError('simulated QML failure')),patch.object(m.shutil,'which',return_value='/fake'):
            with self.assertRaisesRegex(RuntimeError,'simulated QML failure'):m.update(state,targets)
        self.assertEqual((targets['dock']/'version').read_text(),'old Dock')
        self.assertEqual((targets['plugin']/'version').read_text(),'old plugin')
        self.assertEqual(targets['pins'].read_text(),'["org.telegram.desktop"]\n')
        receipt=next((state/'manual-updates').glob('*/receipt.json'))
        self.assertEqual(json.loads(receipt.read_text())['status'],'rolled_back')

    def test_rollback_refuses_symlinked_destination(self):
        targets=self.target_fixture();backup=self.backup_fixture(targets)
        targets['settings'].unlink();targets['settings'].symlink_to(self.base/'elsewhere')
        with self.assertRaisesRegex(RuntimeError,'symlink'):m.rollback(backup,targets)

    def test_disable_failure_does_not_replace_files_watched_by_plugin(self):
        targets=self.target_fixture();backup=self.backup_fixture(targets)
        (targets['dock']/'version').write_text('new Dock')
        with patch.object(m,'run',side_effect=RuntimeError('Noctalia IPC unavailable')):
            with self.assertRaisesRegex(RuntimeError,'Noctalia IPC unavailable'):m.rollback(backup,targets)
        self.assertEqual((targets['dock']/'version').read_text(),'new Dock')

    def test_file_restore_error_never_starts_mixed_release(self):
        targets=self.target_fixture();backup=self.backup_fixture(targets)
        calls=[]
        def run(args,**kwargs):
            calls.append(args);return self.simulated_run(args,**kwargs)
        with patch.object(m,'run',side_effect=run),patch.object(m,'restore_copy',side_effect=OSError('disk write failed')):
            with self.assertRaisesRegex(RuntimeError,'Dock kept stopped'):m.rollback(backup,targets)
        self.assertFalse(any('restart' in call for call in calls))
