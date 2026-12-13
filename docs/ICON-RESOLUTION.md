# Application icon resolution (0.1.4)

## Finding

The previous Dock used `DesktopEntries` followed by `Quickshell.iconPath(name,
"application-x-executable")`. A failed Qt theme lookup immediately became the
generic executable icon. It had no independent recovery for exported application
icons. The Applications editor also relied entirely on the inherited XDG data roots.

In the inspected environment, XDG_DATA_DIRS **already contains** the user and system
Flatpak export roots. Missing XDG_DATA_DIRS is therefore not an established cause.
Nadare's system desktop entry names its exported icon; the local workaround differs
only in replacing that Icon key with an absolute PNG path. The original export PNG
exists and is decodable. Qt can resolve it with the complete theme search paths.
The running service's Qt search paths and cache could not be inspected from the
restricted development environment, so their exact contribution remains unverified.

## Implementation

`app/MacDock/icon_resolver.py` runs as one Dock-owned Python worker shared by all
monitor views. QML sends coalesced JSON batches over stdin and receives file URIs.
Qt's original lookup remains the immediate fallback while the worker is busy.
No shell interpolation, image capture, network request, new daemon or disk cache is used.

- Desktop search respects XDG root precedence and user Hidden masks, then includes
  user/system Flatpak exports even when the session omits them from XDG_DATA_DIRS.
- Exact desktop IDs precede unambiguous case-insensitive ID, StartupWMClass and
  X-Flatpak matches. Display names do not arbitrarily select one of several apps.
- User desktop Icon values and MacDock iconOverrides retain priority.
- Theme lookup reads index.theme, size/scale directories and inheritance, then
  hicolor and unthemed icons/pixmaps. Absolute SVG, PNG and XPM paths are supported.
- Registered AppImages, Wine/Proton launchers and Steam games use the same desktop
  identity mechanism. Embedded icons from unregistered AppImages and unregistered
  Wine executables are not extracted; the existing Qt fallback remains available.
- Positive results remain cached until their file or catalog metadata changes;
  only missing results have a ten-second retry TTL. Successful hits no longer
  trigger a repeated traversal of the icon theme every ten seconds.
- The existing worker blocks in select on stdin and one inotify descriptor.
  Directory edits are coalesced for 150 ms and notify QML to request a fresh
  batch. QML has no periodic icon-refresh timer. Missing directories are covered
  by watches on the nearest existing parent; symlink targets are watched too.
- If inotify is unavailable or coverage is incomplete, a clearly logged ten-second
  metadata fallback preserves updates. This fallback is not the normal idle path.
  Metadata validation on real requests remains; recursive desktop scans occur
  only initially or after catalog/theme edits, not continuously in idle.
- File URI revisions include inode, ctime, mtime and size. Flatpak/OSTree exports
  can retain mtime=0 across updates; mtime alone would leave Qt's image cache stale.

The helper is installed in both Dock and plugin alongside the Applications editor.
Transactional updates back up and restore it with the rest of the release. The
reviewed existing QML variant selecting Luciole is accepted by full-file hash and
retains both its default-app and Trash choices; other local edits remain blocked.

## Checks performed

The real Quickshell Process/SplitParser exchange and Qt Image loading reached
Image.Ready for Nadare's **original system-export PNG**, with XDG_DATA_HOME isolated
only in the test process. No user desktop file was changed. Original Zen, Waywallen,
Steam and Luciole icon files were also resolved and decoded with Qt. These checks
are not a visual test of the installed Dock.

Reproduce the isolated probe without starting a Dock:

```sh
python3 tools/check_icons_qml.py io.github.frostlinuxdev.Nadare --without-user-desktop
```

This machine's Quickshell warns that it was built against Qt 6.12.0 while runtime Qt
is 6.12.1. The offscreen image probe succeeds, but production compatibility needs
checking in the actual session. IPC sockets are unavailable inside the sandbox.

A Python-only sample resolving the original Flatpak export with MacOS-Like-Dark
measured 183 ms cold, 5.5 ms for validation of 5,579 watched metadata paths and
20.4 MiB peak RSS. The same test with the existing absolute-path workaround was
16 ms cold and 12.5 MiB peak RSS. These are samples, not the Dock's total
CPU/GPU/memory delta. The worker
blocks on stdin between requests. GPU/VRAM impact and idle service CPU were not
measurable without access to the user's service/session.

## Installed acceptance

The complete update was installed through the transactional installer in the
actual Hyprland session with Noctalia 5.7.0. Readiness, nonempty application model,
plugin/panel checks and preservation of settings/pins passed. The confirmed
Icon-only Nadare desktop workaround was retired with a backup; the custom PNG
was retained. The user confirmed visual icon, Control and animation acceptance.

The idle CPU regression found before publication was corrected. See
[performance verification](PERFORMANCE-0.1.4.md) for whole-service and per-process
measurements, native filesystem-event checks and limits of the sample.

## Primary references

- [Quickshell 0.3.2 iconPath](https://quickshell.org/docs/v0.3.2/types/Quickshell/Quickshell/)
- [Qt QIcon theme search](https://doc.qt.io/qt-6/qicon.html)
- [XDG Icon Theme Specification](https://specifications.freedesktop.org/icon-theme/latest/)
- [Desktop Entry keys](https://specifications.freedesktop.org/desktop-entry/latest/recognized-keys.html)
