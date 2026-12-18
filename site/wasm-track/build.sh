#!/bin/sh
# Build native + wasm32 freestanding. AIOS_RAM_MB default 256 (browser steroids);
# use AIOS_RAM_MB=64 for Cloudflare-isolate-sized builds.
set -e
cd "$(dirname "$0")"
RAM_MB=${AIOS_RAM_MB:-256}
INIT=$(( (RAM_MB+64)*1024*1024 )); MAX=$(( (RAM_MB+256)*1024*1024 ))
gcc -O3 -march=native -flto -Wall -Wextra -Wno-unused-function -DAIOS_RAM_MB=$RAM_MB -o vcomputer-native vcomputer.c native_main.c -lm
clang --target=wasm32 -O3 -flto -mbulk-memory -msimd128 -fno-exceptions -nostdlib -Wall -Wextra -Wno-unused-function -DAIOS_RAM_MB=$RAM_MB -Wl,--no-entry -Wl,--export-all -Wl,--initial-memory=$INIT -Wl,--max-memory=$MAX -o vcomputer.wasm vcomputer.c
ls -l vcomputer-native vcomputer.wasm; sha256sum vcomputer.c vcomputer.wasm
