# Noctalia 5.7.0 compatibility for MacDock 0.1.4

## Scope and evidence

The compatibility audit changes no Noctalia source or global session environment.
The later icon-performance fix changes cache invalidation and notification only;
Dock appearance, animation and user preferences are preserved.

The audit uses Noctalia release tag `v5.7.0`, commit
`e0a4374110154eda3c0d012f70a4e375f0f33a27`, and the installed
`noctalia v5.7.0 (v5.7.0)` offline CLI. Noctalia remains a native C++/Luau shell;
MacDock remains a separate Quickshell configuration.

| Host release | Supported Plugin API range | MacDock requirement |
| --- | --- | --- |
| 5.4.1 | 3–43 | 42 |
| 5.5.0 | 3–53 | 42 |
| 5.6.0 | 3–56 | 42 |
| 5.7.0 | 3–60 | 42 |

These ranges come from each release's `src/scripting/plugin_api.h`, including
`supportsPluginApiVersion()`. API levels are cumulative. The manifest stays at
42, the level required by its content-height panel. Future host versions remain
blocked until reviewed; this is not an unrestricted version bypass.

## Relevant interfaces

- `plugin_bindings.cpp` still registers `barWidget.setGlyph`, `setText`,
  `setTooltip`, and `panel.render`. Widget presentation/clicks belong to the
  widget host; a widget and a panel remain separate manifest entries.
- `luau_host.cpp` retains direct-argv `noctalia.runAsync(argv, callback)` with a
  boolean launch result and a result table, `getColor()` returning `#RRGGBB`,
  `getSetting()`, `outputs()`, `togglePanel()` and the existing update interval.
  No shell-interpolated commands or plugin-settings IPC writes are introduced.
- `plugin_service_host.cpp` sends `onOutputsChanged` to **services**. The panel
  had assumed the same callback would refresh its cached Hyprland metadata.
  It now compares the ordinary output snapshot on its existing update tick,
  requests metadata only when geometry changes or the panel reopens, coalesces
  overlapping requests and rejects stale replies. It adds no timer or daemon.
- 5.7.0 introduces pixel dimensions and fractional scale metadata (API 59).
  MacDock does not raise its minimum API to read these new fields; the existing
  connector/geometry fields and optional Hyprland metadata remain compatible.
- `config_schema_dock.cpp` retains every field used by Apply Noctalia Dock:
  icon_size, item_spacing, background_opacity, radius, magnification,
  magnification_scale, show_running, auto_hide and smart_auto_hide. Global and
  per-output colorize_icons remain available. `config_schema_shell.cpp` retains
  app_icon_color. The 5.4.1 legacy colorization fallback remains in place.
- API 57 key-repeat, API 58 night-light and API 60 segmented-control additions
  are unused. Umbriel's new window-icon protocol does not apply to Hyprland.
  No changes to the Noctalia Bar, renderer or startup are required.

## Installer checks

Before creating backups or stopping Dock, the installer checks supported host
version, live Noctalia plugin IPC and user systemd manager connectivity. A blocked
bus is distinguished from a stopped unit.

Before replacing installed files, it stages the complete plugin and asks the
**installed Noctalia registry** to validate widget placement in Start/Center/End
and a capsule group using temporary XDG directories. A nonzero exit or unknown
widget/API warning fails the update without stopping the current Dock. No Bar
layout is applied. Existing post-install ready-model/panel/log checks and complete
rollback remain mandatory. Offline validation does not establish live callbacks.

## Tests

- Existing full regression tests, including clean/repeat installation, migrations,
  settings, pins, resolver protocol and installer rollback.
- 5.7.0 update, enable failure, runtime failure and schema rejection; existing
  5.4.1/5.5.0/5.6.0 cases retained.
- Real 5.7.0 offline registry validation against the staged API-42 manifest, all
  Bar lanes and capsule membership. Plugin lint remains a separate check.
- Executed panel Lua under a model of documented callbacks: hotplug without an
  onOutputsChanged call, same-connector resolution change, stale async metadata,
  and no repeated metadata subprocess on unchanged snapshots.
- User-bus failure before creating backups; a zero exit with an unknown-widget
  warning is rejected.

The final regression run passes 152 tests; installed-host plugin lint reports
0 errors and 0 warnings. QML syntax checks pass; icon performance is covered separately in
[performance verification](PERFORMANCE-0.1.4.md).

The Lua host model and offline registry are not visual tests. The update has now also passed real installation checks in Hyprland and user
visual acceptance.

## Execution restrictions and measurements

The initial restricted agent had UID 1000 and the real session variables; user bus, Noctalia,
Wayland and Hyprland sockets exist. Unix socket creation/connect attempts return
EPERM inside the agent. `/run` is mounted read-only and `/proc` has an isolated PID
view. The requested unsandboxed diagnostic command was rejected by the execution
policy (`sandbox_approval: false`). No IPC address, global environment, daemon or
user permission was altered to work around that boundary. The permission profile was subsequently changed and the transactional update
completed through the actual session.

Read-only cgroup accounting is accessible. A 20-second **before-update** sample of
the entire existing `macdock.service` cgroup measured:

- CPU: 0.359% of one core averaged over the sample.
- Cgroup memory.current: 297.8–298.4 MiB (includes charged cache/kernel memory;
  this is not summed process RSS/PSS).
- Anonymous memory at the end: 170.4 MiB; file-backed accounting: 92.9 MiB.
- Process count: consistently 2.

This historical short baseline cannot establish leak freedom or idle GPU/VRAM
impact. For comparable warmed measurements before and after the cache fix, see
[performance verification](PERFORMANCE-0.1.4.md).

## Sources

- [5.7.0 release notes](https://noctalia.dev/changelogs/v5.7.0)
- [Runtime API](https://docs.noctalia.dev/noctalia/v5.7.0/plugins/development/runtime-api/)
- [Entry callbacks and lifecycle](https://docs.noctalia.dev/noctalia/v5.7.0/plugins/development/entries/)
- [Manifest compatibility](https://docs.noctalia.dev/noctalia/v5.7.0/plugins/development/manifest/)
- [Pinned API header](https://github.com/noctalia-dev/noctalia/blob/e0a4374110154eda3c0d012f70a4e375f0f33a27/src/scripting/plugin_api.h)
- [Pinned script host](https://github.com/noctalia-dev/noctalia/blob/e0a4374110154eda3c0d012f70a4e375f0f33a27/src/scripting/luau_host.cpp)
- [Pinned service host](https://github.com/noctalia-dev/noctalia/blob/e0a4374110154eda3c0d012f70a4e375f0f33a27/src/scripting/plugin_service_host.cpp)
- [Codex approvals and sandbox boundaries](https://learn.chatgpt.com/docs/agent-approvals-security)
