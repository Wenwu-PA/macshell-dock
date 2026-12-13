# Icon worker performance verification — 0.1.4

Verified on CachyOS/Hyprland, Noctalia 5.7.0, Quickshell 0.3.2 and two outputs.
The user accepted the displayed icons, Control, magnification and auto-hide after
this fix. Measurements below distinguish startup from warmed idle.

## Findings and correction

The third service process is the shared Python icon resolver. The other processes
are Quickshell and the existing Trash inotifywait helper. No extra renderer,
monitor-specific worker, thread or daemon was introduced by the performance fix.

The initial 5.90% one-core sample was not just dismissed as startup noise. A further
60-second warmed sample averaged **1.424%**, with alternating 10-second windows
reaching **2.48%**. The Python process alone repeatedly reached **2.2%**. QML sent a
request every ten seconds and the resolver expired successful results at that same
interval, unnecessarily probing the theme again. Three profiled request batches
performed about **178,000 stat calls**. The desktop index itself was not continuously
recursively rebuilt during those idle samples.

Successful icons now remain cached until file/catalog metadata invalidates them.
The QML ten-second timer is removed. One inotify descriptor in the existing worker
watches the relevant directories, index files' parents, missing-path parents and
external symlink targets. Events are debounced for 150 ms, then the existing JSON
channel asks QML for a coalesced refresh. Readiness, icon resolution and rendering
remain asynchronous. A request-time consistency check closes the initial
scan/watch-registration race.

Missing results retain bounded retries on new requests. A ten-second metadata
fallback runs only if inotify is unavailable or coverage is incomplete, and logs
that condition. It was **not active** in the verified installation.

## Live results

| Measurement | Before fix, warm | After fix, warm |
| --- | --- | --- |
| Sample duration | 60 seconds | 90 seconds |
| Whole-service CPU, one core | 1.424% average | 0.283% average |
| 10-second CPU windows | 0.322–2.479% | 0.266–0.326% |
| Worker CPU | recurring 2.2% windows | 0 measured CPU ticks |
| Worker read operations | recurring stdin/theme reads | zero throughout the idle sample |
| Process count | 3 | 3 |

During the 90-second after sample the worker remained blocked in `select`, with
one inotify fd and **840 native watches**. It did not receive periodic refresh
requests, read files or rescan directories. Quickshell accounted for the remaining
CPU, and its per-process range was similar before and after the cache fix.

The user's original 0.034% sample was not reproduced under identical controlled
conditions; 0.283% is the measured result, not a claim of restoring exactly 0.034%.
Immediate post-restart samples still include warm-up and should not be called idle.

Cgroup memory.current during the 90-second after sample was **202.0–205.9 MiB**.
It includes cache and kernel accounting and is not summed RSS/PSS. Separate RSS/PSS
measurements are saved in the private local update receipt; they are not personal
configuration files to publish. The freshly updated 20-second sample had PSS
267.5–270.7 MiB and RSS 346.3–351.8 MiB, but still included startup work.

## Invalidation and stability

A temporary NoDisplay desktop entry was created and removed in the real user's
applications directory, then deleted completely. The running Dock requested fresh
icons after both events; an icon-only edit with no desktop-entry change also
triggered the QML refresh through the native notification channel; health remained ready with 10 items and settings.json /
pinned.json hashes were unchanged. No real application was added or pinned.

Ten additional create/remove cycles also reached the running worker. Watch count
remained **840**. After allocating its working sets, worker RSS stayed in the
**51.6–51.9 MiB** range during those cycles, without monotonic growth. This short
stress test does not establish leak freedom over hours or GPU/VRAM behavior.
After this stress workload, a further 20-second warmed sample measured **0.294%**
CPU, **226.7–227.4 MiB** cgroup memory, **293.2–293.3 MiB PSS** and
**374.4–374.5 MiB summed RSS**. The higher retained working set after repeated
catalog rebuilds is reported rather than presenting the lower startup memory as
steady-state. The process count stayed at three.

The patch was installed with the existing transactional installer and full-backup
wrapper. Nadare's Icon-only desktop workaround remains removed, and its original
Flatpak icon remains resolvable. No new QML, Luau or Python runtime errors were
found. Existing Quickshell warnings about its Qt build version and portal app-ID
registration are separate system-package/runtime limitations, not suppressed here.

## Regression coverage

- Positive cache reuse beyond ten seconds without another theme search or walk.
- Higher-priority new icons and deletion invalidate cached results.
- Native inotify edits, ignored unrelated parent files, external symlink updates.
- Real worker subprocess: no unsolicited idle output; filesystem notification,
  refreshed image URI and clean EOF termination.
- Exact old/current Luciole QML variants update without losing user choices;
  additional local edits still block the transaction; failure restores the old Dock.
- Full suite: **152 tests pass**, plugin lint reports zero errors/warnings and
  QML syntax checks pass. The original Nadare PNG also reaches Qt Image.Ready.

The measurement artifacts and recovery copies remain local under .build and
$XDG_STATE_HOME/macdock; neither personal JSON nor logs belong in the public archive.
