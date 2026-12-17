# Native MacDock panel

The Qt Quick executable uses LayerShellQt, wlroots foreign toplevel management,
Hyprland toplevel export, ext-background-effect and the Hyprland event socket.
Noctalia remains the settings UI. The regular QuickShell installation supplies
the QML at build time and is retained for rollback. The generated panel does
not link to QuickShell. The icon theme is read from the original shell.qml.

## Build from the repository root

Install Qt 6 Quick, QML, Network, DBus, private Qt GUI headers, Qt development
tools, LayerShellQt 6, Wayland development files, wayland-protocols, GLib,
json-c, pkg-config, gcc, g++, Python 3 and Pillow. Use the same Qt version for
the headers and the running desktop. Set LAYER_PREFIX to the prefix containing
include/LayerShellQt and lib/qt6/plugins if LayerShellQt is outside /usr.

```sh
bash native/build.sh
bash native/panel/build.sh
python3 native/panel/smoke.py .build/panel
python3 native/panel/smoke.py .build/panel --exercise
python3 native/panel/monitors.py .build/panel
python3 native/panel/ipc.py .build/panel
python3 native/panel/compare.py .build/panel
```

The optional argument to build.sh selects another MacDock QML directory.
The tests display temporary click-through layers. The exercise uses synthetic
mouse events, two or more pinned items and a synthetic window. The comparison
uses QML item grabs, excludes compositor blur, and expects a single selected
screen and a stable application list. IPC tests use a private bus and a stub
for the Noctalia command. Tests copy settings to temporary directories.

## Local activation

Run `python3 native/panel/switch.py` with the original user service active.
The switch requires the standard ~/.local/bin/macdock launcher and the
installed Noctalia MacDock plugin. It replaces that launcher and adapts the
plugin's Python command routing to D-Bus. Backups and binaries live under
~/.local/share/macdock-native. In the current login only, a systemd user
drop-in sets KillMode=process for macdock.service to preserve programs
previously launched inside its cgroup. New applications use separate scopes.
The switch checks the unit, IPC status, plugin status and Wayland layer
ownership. Failed activation restores the prior files.

Use `macdock status`, `macdock settings` and
`python3 native/panel/measure.py 30` to inspect the running panel. Run
`python3 native/panel/switch.py --rollback` before updating QuickShell,
the MacDock plugin, or replacing the native installation. Rollback checks
the launcher and bridge against the hashes written at activation.

The XML protocol definitions retain the upstream notices from
[hyprland-protocols](https://github.com/hyprwm/hyprland-protocols/blob/main/protocols/hyprland-toplevel-export-v1.xml)
and [wlr-protocols](https://github.com/swaywm/wlr-protocols/blob/master/unstable/wlr-foreign-toplevel-management-unstable-v1.xml).
