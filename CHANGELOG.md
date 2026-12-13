# Changelog

## 0.1.4 — 2026-12-13

- Audit Noctalia 5.7.0's cumulative API 3–60 while retaining Plugin API 42 and
  compatibility with 5.4.1, 5.5.0 and 5.6.0.
- Validate staged plugin registration with the installed host before replacing
  files; fail before backups when the user systemd bus is inaccessible.
- Refresh panel monitor metadata from output snapshots: onOutputsChanged belongs
  to services, and stale asynchronous metadata must not overwrite newer geometry.

- Remove repeated idle icon searches: cache positive hits until invalidation and
  replace QML's ten-second refresh timer with inotify in the existing worker.
- Keep missing-icon retries and a logged metadata fallback when native watching
  is unavailable, without creating an additional process.
- Verify live installation, Native Blur readiness and user visual acceptance on
  Noctalia 5.7.0; preserve Nadare's exported icon without a per-app desktop override.
- Resolve application icons asynchronously from XDG desktop entries, active theme
  inheritance and hicolor, including user/system Flatpak exports absent from XDG_DATA_DIRS.
- Preserve user desktop overrides and explicit custom icons; reject ambiguous class aliases.
- Bound missing-icon caching and invalidate replaced files even when OSTree preserves mtime=0.
- Install the shared resolver with both the Dock and the control bridge, with rollback.
- Derive the archive version from the plugin manifest.

## Unreleased

- Remove the Material app icon mode and clean up its installed shader and settings on update.
- Support updating MacDock Control on Noctalia 5.6.0.

- Split **Apply Noctalia** and **Undo Noctalia** into separate controls.
  Repeated imports retain one original snapshot; Undo restores it in a single
  click and suspends icon-color sync until the next Apply.
- Keep Apply/Undo responsive after slider changes and verify Undo on disk.
- Prevent concurrent Noctalia palette sync from reapplying icon tint after Undo.
- Prevent the launcher lock from being inherited by Dock-launched applications
  (notably Zen Browser), which previously blocked service restarts.
- Treat `systemctl --user reset-failed` as optional if the unit is unloaded,
  including during installer rollback.
- Follow Noctalia 5.5.0's `dock.colorize_icons` and per-monitor overrides while
  preserving the 5.4.1 global-toggle fallback.
- Import compatible Noctalia Dock settings without modifying pins or unrelated
  preferences, and keep snapshots recoverable after Undo.
- Accept Noctalia 5.5.0 as well as 5.4.1 in the update preflight; avoid
  rejecting valid version output without the `v` prefix.
- Follow Noctalia's live app-icon palette and colorization toggle.
- Recover autostart after graphical login even when a previous session left
  the `integration-owned` marker; preserve independently running Dock instances.

## v0.1.0 — prepared, unreleased

- Standalone MacShell-derived Dock using native compositor blur.
- Compact Noctalia control widget and panel with JSON-backed preferences.
- Canonical desktop-entry matching, pin persistence and icon overrides.
- Reactive settings synchronization with stale-response protection.
- Coordinated reveal geometry and verified process restart handling.
- Staged installation, one-time migration, full backups and rollback.
- Removed working Liquid Glass and experimental Noctalia components.

The initial 0.1.0 source preparation was not published as a GitHub Release.
