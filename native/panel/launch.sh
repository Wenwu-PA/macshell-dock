#!/bin/bash
set -eu
cd "$(dirname "$0")"
export QT_QPA_PLATFORM=wayland
exec ./macdock "$@"
