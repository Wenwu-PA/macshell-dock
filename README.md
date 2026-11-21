# MacDock

A standalone macOS-style Dock for Hyprland, with native compositor blur and a small Noctalia control widget.
Built with Quickshell/QML, a Python bridge and Noctalia Luau plugins. Derived from MacShell; see [NOTICE](NOTICE).

## Screenshot

A verified desktop screenshot is not available yet. No mockup is presented as a running application.

## Features

- Native Hyprland blur confined to the rounded Dock body.
- Hover magnification, neighboring-icon falloff, launch and hide/show animations.
- Never / Always / Smart auto-hide, pinned applications and optional window previews.
- XDG icon themes, custom app icons and canonical desktop-entry resolution.
- Automatic display selection, explicit monitor selection and All Monitors.
- MacDock Control Bar widget for restart, enable, autostart, display, icon size/spacing and background opacity.
- Atomic settings writes, staged updates, backups and rollback.

## Requirements

- Linux with Hyprland/Wayland; Quickshell 0.3.2 and Python 3.11+.
- Qt 6 Quick, Quick Effects and Multimedia (provided through your distribution's Quickshell dependencies).
- Noctalia 5.4.1, 5.5.0 or 5.6.0 / Plugin API 42 for the optional control integration.
- `inotify-tools`, `xdg-utils`, user systemd; an installed XDG icon theme.
- Native blur requires compositor support for `ext-background-effect-v1` and enabled compositor blur.

MacOS-Like is supported if already installed. No icon theme, font or wallpaper is bundled.
The Dock falls back to its translucent body when compositor blur is unavailable.

## Installation

```sh
git clone https://github.com/Wenwu-PA/macshell-dock.git
cd macshell-dock
./install.sh --deps # Arch/CachyOS: review the pacman packages before running
./install.sh
qs -c MacDock
```

The first install checks dependencies and chooses an installed icon theme. Run it as your regular user.
For an explicit theme, use `./install.sh --theme THEME_DIRECTORY_NAME`.
Stop a running Dock before a standalone installation; `~/.local/bin/macdock stop` targets this configuration only.
Noctalia and Hyprland are not replaced. No global blur strength is changed.

## Configuration

User preferences live in `$XDG_CONFIG_HOME/macdock/settings.json` (default `~/.config/macdock/settings.json`).
Pins live in `pinned.json`. Unknown keys are retained. These personal files are not part of the repository.
See [configuration](docs/CONFIGURATION.md) for advanced preferences and pin/icon behavior.

## Noctalia Integration

With Noctalia running in the actual Wayland session:

```sh
./install.sh --plugin
```

Open Noctalia's Bar widget editor, search **MacDock Control** and add it to Start, Center or End.
Capsule groups use the host's normal presentation. Clicking `wenwu/macdock:widget` toggles the existing
`wenwu/macdock:control` panel. The installer never places widgets in your Bar automatically.
The compact panel is the only custom settings UI; plugin Settings has no duplicate Dock parameters.

### Noctalia icon colors and reversible Dock import

While Noctalia color sync is active, MacDock follows **Dock → Effects → Colorize App Icons** (Noctalia 5.5.0 and 5.6.0) and
**Appearance → Interface → App Icon Color** palette role (including `primary_container`).
On Noctalia 5.4.1 the legacy global colorization switch is used. Selecting a color without
enabling Dock icon colorization leaves the original full-color app icons unchanged.
Palette and light/dark changes propagate while the plugin service is running and color sync is enabled.

Enable **Material App Icons** at the bottom of the MacDock Control panel for a multi-tone icon
palette. Shaded areas follow Material Widgets' blur transparency and true black when enabled.
Otherwise they use Noctalia's surface color and the Dock's **Background Opacity** (20–80%).
Details use Noctalia's secondary, tertiary and primary colors.
This optional mode updates with the palette and takes precedence over the single-color tint.

The **Apply Noctalia Dock** button beside **Restart Dock** copies the compatible global Noctalia
Dock settings once: icon size/spacing, opacity, radius, magnification, running apps and hide mode.
It does **not** enable the stock Noctalia Dock or replace MacDock pins, monitor preference,
autostart, enabled state or custom icons. An import backup is created under
`$XDG_STATE_HOME/macdock/import-backups/`. A separate **Undo Noctalia** button restores
the Dock values from before the first Apply, preserving unrelated settings and pins. Multiple
Apply clicks share the same baseline; one Undo cancels the entire import session, including
automatic single-color tint. Apply enables that sync again. The Material App Icons toggle is independent.
Undo also works after reopening the panel. Later Noctalia Dock edits require another Apply click.

The plugin also starts its owned `macdock.service` after each graphical login when **Enable Dock**
and **Autostart** are on. The service ownership marker survives logout; it is not treated as proof
that a Dock process is still running. If the service is already starting, the plugin does not
restart it. An independently running Dock is left untouched.

## Updating

```sh
git pull --ff-only
./install.sh --plugin-update
```

Integration updates require live Noctalia IPC. The installer validates known versions/local changes, stages
all scripts and QML, migrates preferences once, restarts the existing service, checks readiness and rolls back
failed acceptance. Unknown local edits are refused. Backups live under `$XDG_STATE_HOME/macdock/plugin-backups`.
Do not copy only plugin.toml: manifest, Luau, bridge and QML must be updated together.
Standalone installs can be repeated using `./install.sh` after stopping the Dock; preferences and pins are retained.

## Uninstallation

```sh
./install.sh --plugin-remove # with Noctalia running; remove your placed widget through its editor too
~/.local/bin/macdock stop
./uninstall.sh
```

User settings/pins and recovery backups are retained. Bar layouts are not rewritten.
Autostart is opt-in: `python3 tools/manage.py autostart on --backend systemd`; consult `--help` before changing it.

## Troubleshooting

```sh
~/.local/bin/macdock status
systemctl --user status macdock.service
journalctl --user -u macdock.service -n 50
noctalia plugins lint noctalia/plugin
```

`noctalia msg plugins list` requires the running shell. The command is `plugins`, not `plugin`.
See [troubleshooting and recovery](docs/TROUBLESHOOTING.md).

## Known Limitations

- Experimental v0.1.0 source preparation: live Hyprland/NVIDIA visual acceptance is outstanding. Automated/offscreen
  checks do not establish flicker-free reveal, working compositor blur or capsule input behavior.
- Native blur intensity follows compositor settings; MacDock does not change global blur settings.
- Some advanced preferences are JSON-only; Control deliberately has no scrolling or secondary editor pages.
- No screenshot, live wallpaper capture or custom optical shader is used.
- Installer version validation accepts Noctalia 5.4.1, 5.5.0 and 5.6.0 with Plugin API 42.

## Development

```sh
python3 tools/check.py
noctalia plugins lint noctalia/plugin
python3 tools/check_reveal_geometry.py # optional offscreen Qt animation probe
```

The tests include isolated installation, update, persistence and rollback scenarios. Hardware/display acceptance
must be performed separately. MIT license and original copyright notices are retained.
