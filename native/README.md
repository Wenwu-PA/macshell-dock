# MacDock native icon worker

This first migration step keeps the existing QuickShell panel, animations, window
capture and Noctalia control plugin. The C++ worker replaces only the long-lived
Python icon lookup process. It communicates over stdin/stdout and exits on EOF.
The Python module remains importable by the bridge.

From the project root, with C++20, pkg-config, GLib and json-c installed, run

```sh
bash native/build.sh
python3 native/test-icons.py .build/native/macdock-icons
python3 native/compare.py .build/native/macdock-icons ~/.config/quickshell/MacDock
COMPARE_DOCK=1 python3 native/bench.py .build/native/macdock-icons original native
```

The comparison checks installed desktop entries against the existing Python
implementation. The optional Wayland test needs Pillow and creates temporary
click-through panels with copied settings. It compares QML item grabs at rest
and with simulated magnification. Omit COMPARE_DOCK to sample process memory.
Pass a running dock PID to bench.py instead of a mode to sample it without
creating a panel. The experimental basic mode is for comparisons only.

For an active macdock.service using the original Python entry point, run
`python3 native/install.py`. This restarts MacDock after checking its control group, verifies health and
worker identity, and rolls back on a failed health check. Use
`python3 native/install.py --rollback` before updating the plugin or reinstalling.
The wrapper falls back to Python if the executable is missing or cannot start.
Existing settings, pinned apps, the selected icon theme and the Noctalia plugin
are left in place. The regular installer still ships the Python worker.
