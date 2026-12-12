# MacDock 0.1.4 — icon lookup recovery

Prepared source update; not yet accepted in the installed Hyprland session.

- Audited Noctalia 5.7.0/API 60 host compatibility while retaining minimum API 42.
- Staged host-registration checks and corrected monitor hotplug metadata refresh.
- Shared asynchronous icon resolver for native and exported applications.
- Active-theme inheritance, hicolor and Flatpak export fallback without global
  environment changes or per-application hardcoding.
- Preserve custom desktop/icon overrides and handle file URI escaping.
- Refresh missing/replaced icons, including OSTree files with zero timestamps.
- Transactional installation includes the resolver and preserves reviewed Luciole
  file-manager preferences.

See [icon resolution and acceptance](ICON-RESOLUTION.md). Installation, live
rendering, post-update Flatpak behavior and total resource impact remain to be
verified before publishing a GitHub Release. Pins and settings are not bundled.
