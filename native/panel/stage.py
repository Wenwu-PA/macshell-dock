"""Generate native bindings around the user's installed MacDock QML."""
from pathlib import Path
import re, shutil, sys
src,out=map(Path,sys.argv[1:])
out.mkdir(exist_ok=True,parents=True)
for f in ["CornerBorder.qml","Spring.qml","DockGlassPanel.qml","config_store.py","Fonts.js","I18n.js","CaptureGate.js"]:
    shutil.copy2(src/f,out/f)
shutil.copytree(src/"lang",out/"lang",dirs_exist_ok=True)
def write(name,s):
    s=re.sub(r'^import Quickshell.*$', '', s, flags=re.M)
    s=s.replace('import QtQuick\n','import QtQuick\nimport Dock.Native 1.0\n',1)
    s=s.replace("Quickshell.","host.").replace("Hyprland.","host.").replace("target: Hyprland","target: host")
    s=s.replace("ToplevelManager.toplevels","host").replace("DesktopEntries.applications","apps").replace("DesktopEntries.","host.")
    s=s.replace("host.screens","Application.screens").replace('Scope {','Item {')
    (out/name).write_text(s)
s=(src/"shell.qml").read_text()
s=s[:s.index('        // forget admission')]+'''
        Connections {
            target: host
            function onRawEvent(event) {
                if (event.name==="openwindow" || event.name==="closewindow") {
                    sharedHub.churn=true; churnRelease.restart()
                }
                if (event.name==="closewindow") {
                    const addr=event.data.replace(/^0x/,"")
                    sharedHub.closingWins=Object.assign({},sharedHub.closingWins,{[addr]:true})
                    closingForget.restart()
                }
            }
        }
    }
    MacDock { id: macDock; hub: sharedHub }
    function health() {
        return JSON.stringify({app:"MacDock",ready:startupSettled && macDock.settingsReady &&
            macDock.dockEnabled && macDock.appCount>0 && host.panelCount>0,
            screens:Application.screens.map(s=>s.name),items:macDock.appCount,
            dockStyle:macDock.dockStyle,background:"native compositor blur",
            settings:{iconSize:macDock.iconSize,magnification:macDock.magnification,glassOpacity:macDock.glassOpacity}})
    }
    function stop() { macDock.requestStop() }
    function settings() { macDock.openPrefs("dock") }
    function toggle() { macDock.togglePrefs("dock") }
    function capture(on) { macDock.windowCapture=on }
}
'''
write("shell.qml",s.replace("ShellRoot {","Item {"))
write("SafeCapture.qml",(src/"SafeCapture.qml").read_text())
s=(src/"MacDock.qml").read_text()
def replace(a,b):
    global s
    if a not in s: raise RuntimeError(a)
    s=s.replace(a,b,1)
def section(a,b,text):
    global s
    start=s.index(a)
    s=s[:start]+text+s[s.index(b,start):]
replace('    Variants {','    Instantiator {')
replace('        PanelWindow {','        delegate: Window {')
section('            screen: modelData','            readonly property var output:', '''            property bool configured: false
            property int zone: root.reserveSpace && win.hideMode === "never" ? win.bgHeight+win.margin : 0
            property bool overlay: root.layerMode === "overlay"
            onZoneChanged: if(configured) host.adjust(win, zone, overlay)
            onOverlayChanged: if(configured) host.adjust(win, zone, overlay)
            Component.onCompleted: {
                host.configure(win,modelData.name,false,maskItem,blurBody)
                host.adjust(win,zone,overlay)
                configured=true
            }
''')
section('            visible: root.visibleDockScreens','                id: tearWin','''            visible: configured && root.visibleDockScreens.includes(modelData)
            color: "transparent"
            width: modelData.width
            height: win.windowHeight
            Window {
''')
section('                screen: win.modelData','                // the window where','''                property bool configured: false
                Component.onCompleted: { host.configure(tearWin,win.modelData.name,true,null,null); configured=true }
                visible: configured && (ui.tearing || tearLaunch.running || tearHome.running || ghostFade.running || oldOut.running)
                width: win.modelData.width
                height: win.modelData.height
                color: "transparent"
''')
replace('id: blurBody','id: blurBody\n                    property int corner: Math.round(Math.min(root.cornerRadius,dock.height/2))')
replace('id: ui\n','id: ui\n                objectName: "dockUI"\n')
replace('id: iconWorker\n        command: ["python3", decodeURIComponent(Qt.resolvedUrl("icon_resolver.py").toString().replace("file://", ""))]', 'id: iconWorker\n        command: host.iconCommand')
if "if (result.changed)" not in s:
    replace("const result=JSON.parse(data);","const result=JSON.parse(data); if(result.changed){ root.refreshIcons(); return }")
s=re.sub(r'    Timer \{ interval: 10000;.*refreshIcons.*\n','',s)
replace('var v = Hyprland.toplevels.values;', 'var v = host.values;')
replace('if (v[i].wayland === tl)', 'if (v[i] === tl)')
replace('Hyprland.monitorFor(win.modelData)', 'root.monData.find(m=>m.name===win.modelData.name)')
s=s.replace('Hyprland.monitorFor(win.modelData)', 'root.monData.find(m=>m.name===win.modelData.name)')
replace('root.computeBusy(JSON.parse(text));','const clients=JSON.parse(text); host.geometry(clients); root.computeBusy(clients);')
replace('function onRawEvent(event) { busyDebounce.restart();', 'function onRawEvent(event) { if (event.name.startsWith("screencast")) return; busyDebounce.restart();')
replace('readonly property bool tucked: wantsHide','readonly property bool tucked: !host.compare && wantsHide')

# Qt exposes monitor coordinates as virtualX/virtualY.
s=s.replace("win.modelData.x","win.modelData.virtualX").replace("win.modelData.y","win.modelData.virtualY")
s=s.replace("root.outputSettings = {};", "if (!root.outputSettings) root.outputSettings = {};")
replace("generation:iconGeneration,size:", "generation:iconGeneration,theme:host.theme,size:")
replace("function cellIconSrc(it) {","function cellIconSrc(it) {\n        const theme = host.theme;")
replace("if (ent && typeof ent.execute === \"function\") { try { ent.execute(); ok = true; } catch (err3) { ok = false; } }", "if (ent) ok = host.launch(ent.id);")
section("    property bool refreshPending:", "    // Match the 0.3.0", "    function refreshBusy() { host.refresh() }\n")
section("    Process {\n        id: monProc","    Connections {\n        target: Hyprland", """    Connections {
        target: host
        function onThemeChanged() { root.refreshIcons() }
        function onSnapshot(monitors, clients) {
            root.monData = JSON.parse(monitors)
            const list = JSON.parse(clients)
            host.geometry(list)
            root.computeBusy(list)
        }
    }
""")
write('MacDock.qml',s)
