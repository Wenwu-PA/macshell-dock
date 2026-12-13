# MacDock 0.1.4

Application icon recovery and an idle CPU fix, with Noctalia 5.7.0 support.

- Resolve native, registered AppImage/Wine/Steam and user/system Flatpak icons
  through desktop identity, active-theme inheritance and hicolor.
- Preserve user desktop/custom-icon precedence and escape file URIs correctly.
- Detect replaced icons even when Flatpak/OSTree preserves a zero mtime.
- Cache successful lookups until invalidation; replace periodic idle searches with
  filesystem events in the existing worker. No additional process is introduced.
- Retain Plugin API 42 and earlier supported Noctalia versions; correct monitor
  metadata hotplug updates and validate staged registration before deployment.
- Include a recoverable local update runner and preserve reviewed Luciole choices.

**Verified:** transactional live update, settings/pin preservation, ready nonempty
Dock, 152 tests, plugin lint, QML syntax, native filesystem refresh notifications
and user visual acceptance on CachyOS/Hyprland with Noctalia 5.7.0.

Warmed whole-service CPU decreased from 1.424% to 0.283% of one core in this test.
The icon worker did zero reads/CPU ticks over the 90-second idle sample. The three
service processes remain Quickshell, the shared resolver and the Trash watcher.

Native Blur, magnification and animations are retained. The Icon-only Nadare
workaround was backed up and removed; no per-app workaround is bundled.

## Install / update

```sh
git clone https://github.com/Wenwu-PA/macshell-dock.git
cd macshell-dock
git switch --detach v0.1.4
./install.sh                  # new standalone installation
./install.sh --plugin         # optional Noctalia Control widget/panel
# Existing installations instead use: ./install.sh --plugin-update
```

Run as your regular user in the live Hyprland/Noctalia session. The source archive
contains the same installer. Updates create backups and roll back failed readiness
checks. See README for dependencies and uninstallation.

## Limits

One shared Python process performs asynchronous icon discovery. Inotify failure
falls back to a logged bounded metadata check. Native Blur depends on compositor
support. Unregistered embedded AppImage/Wine icons are not extracted. Live hardware
acceptance covers this machine; other compatible hosts still need their own checks.
Startup measurements differ from warm idle; short tests cannot prove absence of
long-term leaks. See [performance verification](PERFORMANCE-0.1.4.md).
