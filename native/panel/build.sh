#!/bin/bash
set -eu
cd "$(dirname "$0")"
out=${OUT:-../../.build/panel}
layer=${LAYER_PREFIX:-/usr}
mkdir -p "$out/lib/qt6/plugins"
python3 stage.py "${1:-$HOME/.config/quickshell/MacDock}" "$out"
cp *.qml "$out/"
cp launch.sh "$out/"
cp "$layer/lib/libLayerShellQtInterface.so.6" "$out/lib/"
mkdir -p "$out/lib/qt6/plugins/wayland-shell-integration"
cp "$layer/lib/qt6/plugins/wayland-shell-integration/liblayer-shell.so" "$out/lib/qt6/plugins/wayland-shell-integration/"
cp "${ICONS:-../../.build/native/macdock-icons}" "$out/"
qt=$(pkg-config --variable=includedir Qt6Gui)
v=$(pkg-config --modversion Qt6Gui)
for f in export foreign background; do
    xml=$f.xml
    if [[ $f == background ]]; then xml=/usr/share/wayland-protocols/staging/ext-background-effect/ext-background-effect-v1.xml; fi
    wayland-scanner client-header "$xml" "$out/$f.h"
    wayland-scanner private-code "$xml" "$out/$f.c"
    gcc -fPIC -c "$out/$f.c" -o "$out/$f.o"
done
cat capture.inc panel.cpp > "$out/meta.h"
"$(pkg-config --variable=libexecdir Qt6Core)/moc" $(pkg-config --cflags-only-I Qt6Quick) "$out/meta.h" -i -o "$out/panel.moc"
g++ -std=c++20 -O2 -fPIC -Wall -Wno-attributes -I"$out" -I"$qt/QtGui/$v" -I"$qt/QtGui/$v/QtGui" -I"$qt/QtCore/$v" -I"$qt/QtCore/$v/QtCore" -I"$layer/include" panel.cpp "$out"/{export,foreign,background}.o -L"$layer/lib" -Wl,-rpath,'$ORIGIN/lib' -lLayerShellQtInterface $(pkg-config --cflags --libs Qt6Quick Qt6Network Qt6DBus wayland-client glib-2.0) -o "$out/macdock"
