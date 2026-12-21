#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
mkdir -p dist
clang --target=wasm32 -O3 -nostdlib -Wl,--no-entry -Wl,--export=buffer -Wl,--export=crc32 -Wl,--export=runs -Wl,--export-memory -Wl,--strip-all -o dist/edge.wasm edge.c
node -e 'const b=require("fs").readFileSync("dist/edge.wasm");const e=new WebAssembly.Instance(new WebAssembly.Module(b)).exports;new Uint8Array(e.memory.buffer,e.buffer(),9).set(Buffer.from("123456789"));if((e.crc32(9)>>>0)!==0xcbf43926||e.runs(9)!==9)process.exit(1);console.log("edge WASM self-test passed")'
# Resolve the source commit associated with the exact published npm release.
version=0.5.494
sha="$(npm view "v86@$version" gitHead)"
[[ "$sha" =~ ^[0-9a-f]{40}$ ]] || { echo "No verifiable source commit for v86@$version; aborting" >&2; exit 1; }
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT
git clone --filter=blob:none https://github.com/copy/v86.git "$work/v86"
git -C "$work/v86" checkout --detach "$sha"
rustup target add wasm32-unknown-unknown
make -C "$work/v86" all
make -C "$work/v86" build/v86-fallback.wasm
mkdir -p dist/build dist/bios
cp "$work/v86/build/"{libv86.js,v86.wasm,v86-fallback.wasm} dist/build/
cp "$work/v86/bios/"{seabios.bin,vgabios.bin} dist/bios/
cp "$work/v86/LICENSE" dist/LICENSE
printf 'v86=%s\nsource=%s\n' "$version" "$sha" > dist/SOURCE
(cd dist && sha256sum edge.wasm build/* bios/* LICENSE SOURCE > SHA256SUMS)
echo "Build complete. Review and promote manually; production is not automatically modified."
