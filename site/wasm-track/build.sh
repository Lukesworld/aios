#!/bin/sh
# Build native + wasm32 freestanding (clang, no emscripten needed).
set -e
cd "$(dirname "$0")"
gcc -O3 -march=native -Wall -Wextra -Wno-unused-function -o vcomputer-native \
  vcomputer.c native_main.c -lm
clang --target=wasm32 -O3 -nostdlib -Wall -Wextra -Wno-unused-function \
  -Wl,--no-entry -Wl,--export-all -Wl,--initial-memory=134217728 \
  -Wl,--max-memory=268435456 \
  -o vcomputer.wasm vcomputer.c
ls -l vcomputer-native vcomputer.wasm
sha256sum vcomputer.c vcomputer.wasm
