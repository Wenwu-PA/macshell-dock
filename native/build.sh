#!/bin/bash
set -eu
cd "$(dirname "$0")"
out=${1:-../.build/native}
mkdir -p "$out"
g++ -std=c++20 -Wall -Wextra -O2 icons.cpp -o "$out/macdock-icons" $(pkg-config --cflags --libs glib-2.0 json-c)
