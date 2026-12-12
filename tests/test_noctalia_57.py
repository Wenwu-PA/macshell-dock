"""5.7 compatibility: real offline registry, fail-closed preflight, panel snapshots.
The Lua runtime tests model documented host callbacks; they are not live UI tests.
"""
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import tomllib
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('install_57',ROOT/'tools/plugin_install.py')
installer=importlib.util.module_from_spec(spec);spec.loader.exec_module(installer)

class Compatibility(unittest.TestCase):
    def test_manifest_stays_at_backward_compatible_api42(self):
        manifest=tomllib.loads((ROOT/'noctalia/plugin/plugin.toml').read_text())
        self.assertEqual(manifest['plugin_api'],42)
        self.assertFalse(manifest.get('setting'))

    def test_exact_supported_versions_preserve_old_releases(self):
        for version in ('5.4.1','5.5.0','5.6.0','5.7.0'):
            with self.subTest(version=version):
                installer.validate_noctalia_version('noctalia v'+version+' (package build)')
        for version in ('5.4.0','5.7.1','5.8.0','4.0.0'):
            with self.subTest(version=version),self.assertRaises(RuntimeError):
                installer.validate_noctalia_version('noctalia '+version)

    @unittest.skipUnless(shutil.which('noctalia'),'Noctalia unavailable')
    def test_real_host_resolves_staged_api42_widget_and_capsules(self):
        with tempfile.TemporaryDirectory() as tmp:
            installer.validate_plugin_registration(ROOT/'noctalia/plugin',Path(tmp))

    def test_registration_rejection_propagates_diagnostic(self):
        with tempfile.TemporaryDirectory() as tmp,patch.object(installer.subprocess,'run',return_value=subprocess.CompletedProcess([],1,'','unsupported plugin API')):
            with self.assertRaisesRegex(RuntimeError,'unsupported plugin API'):
                installer.validate_plugin_registration(ROOT/'noctalia/plugin',Path(tmp))

    def test_silent_fallback_to_unknown_widget_is_not_success(self):
        with tempfile.TemporaryDirectory() as tmp,patch.object(installer.subprocess,'run',return_value=subprocess.CompletedProcess([],0,'warning: unrecognized widget type','')):
            with self.assertRaisesRegex(RuntimeError,'unrecognized widget'):
                installer.validate_plugin_registration(ROOT/'noctalia/plugin',Path(tmp))

    def test_user_bus_failure_aborts_before_backup_or_stop(self):
        with tempfile.TemporaryDirectory() as tmp:
            base=Path(tmp);calls=[]
            def run(args,**kwargs):
                calls.append(args)
                failed=args[:4]==['systemctl','--user','show','--property=Version']
                return subprocess.CompletedProcess(args,1 if failed else 0,'','Operation not permitted' if failed else '')
            env={'XDG_CONFIG_HOME':str(base/'config'),'XDG_DATA_HOME':str(base/'data'),'XDG_STATE_HOME':str(base/'state')}
            with patch.dict(os.environ,env),patch.object(sys,'argv',['plugin_install.py','--plugin-update']),patch.object(installer.subprocess,'check_output',return_value='noctalia v5.7.0'),patch.object(installer.subprocess,'run',side_effect=run):
                with self.assertRaisesRegex(RuntimeError,'User systemd bus unavailable; no files changed'):
                    installer.main()
            self.assertEqual(list(base.iterdir()),[])
            self.assertFalse(any('stop' in call for call in calls))

    @unittest.skipUnless(shutil.which('lua'),'Lua unavailable')
    def test_panel_hotplug_uses_snapshot_tick_and_rejects_stale_metadata(self):
        script=r'''
local tree=nil
local outputs={{name="A",description="Monitor A",width=1280,height=720,scale=1}}
local geometryCalls=0
local pending={}
ui=setmetatable({}, {__index=function(_,kind)return function(props,children)props.kind=kind;props.children=children;return props end end})
panel={render=function(value)tree=value end}
noctalia={outputs=function()return outputs end,pluginDir=function()return "." end,log=function()end,setUpdateInterval=function()end}
noctalia.json={decode=function(v)return v end,encode=function(v)
 if type(v[1])=="table" then
  local parts={};for _,o in ipairs(v)do for i=1,7 do table.insert(parts,tostring(o[i]))end end
  return table.concat(parts,"|")
 end
 return v
end}
noctalia.runAsync=function(args,callback)
 local action=args[3]
 if action=="monitors" then geometryCalls=geometryCalls+1;table.insert(pending,callback);return true end
 local result={}
 if action=="settings" then result={enabled=true,automatic=true,monitor="@auto",iconSize=52,spacing=6,glassOpacity=.42}
 elseif action=="status" then result={app="MacDock",ready=true} end
 if callback then callback({exitCode=0,stdout=result,stderr="",timedOut=false})end
 return true
end
'''
        script+='dofile('+json.dumps(str(ROOT/'noctalia/plugin/panel.luau'),ensure_ascii=False)+')\n'+r'''
local function find(node,key)
 if node.key==key then return node end
 for _,child in ipairs(node.children or {})do local got=find(child,key);if got then return got end end
end
onOpen({});assert(geometryCalls==1)
-- Unchanged snapshots must not launch additional Hyprland metadata queries.
update();update();assert(geometryCalls==1)
-- A second output appears before the first metadata callback finishes.
outputs={{name="B",description="Monitor B",width=1920,height=1080,scale=1}}
update();assert(geometryCalls==1)
pending[1]({exitCode=0,stdout={{name="A",width=1280,height=720}},stderr="",timedOut=false})
assert(geometryCalls==2)
pending[2]({exitCode=0,stdout={{name="B",width=1920,height=1080,refreshRate=144}},stderr="",timedOut=false})
local picker=find(tree,"display-picker")
assert(string.find(picker.options[2],"B",1,true))
assert(string.find(picker.options[2],"1920×1080",1,true))
assert(string.find(picker.options[2],"144 Hz",1,true))
update();assert(geometryCalls==2)
-- A resolution change on the same connector is detected too.
outputs[1].width=2560;update();assert(geometryCalls==3)
'''
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'host.lua';path.write_text(script)
            result=subprocess.run(['lua',str(path)],capture_output=True,text=True)
            self.assertEqual(result.returncode,0,result.stderr)
