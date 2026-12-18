# Reproduce AIOS v20 (exact VM)

This repo contains the complete source and exact binaries the live VM/site runs.

## Exact binaries
`python3 tools/restore_binaries.py` reconstructs and SHA-256-verifies:
`site/guest.img`, `site/state.img`, `site/vcomputer.wasm`, `site/snapshot.bin.gz`,
icons, `site/fb-ready.webp`, ai-core/ai-core-v2 int8 weights, `build/aios-v2.iso`.
Parts are base64 text under `binaries/` (see `binaries/MANIFEST.json`) so the
snapshot push route (UTF-8 only) carries them losslessly.

## Rebuild from source
- Guest OS: `./build-v2.sh` (gcc/ld/objcopy/python3) -> `build/v2/boot.img`
  (= live `site/guest.img`), `build/aios-v2.iso`, `build/state-v2.img`
  (= live `site/state.img` seed).
- WASM emulator: `site/wasm-track/build.sh` (gcc + clang wasm32) ->
  `vcomputer.wasm`. Source: `site/wasm-track/vcomputer.c`.
- Site: serve `site/` statically; Worker source `site/worker-small.js`.
- Models: own ai-core weights in `ai-core*/` (int8 exact above; float weights
  regenerable via `ai-core*/train.py`); SmolLM2-135M lazy-download pinned in
  `site/open-weights/NOTICE.md`+checksums; Qwen2.5-Coder-7B plan/adapter in
  `models/qwen-coder-7b/PLAN.md`; own 709M manifest/hash in `models/own-709m/`
  (676MiB weights stay in Drive, hash-verified, not in Git).
- Colab training: `colab/` notebook + scripts.

## Verify
`python3 tools/restore_binaries.py` (hashes), then site tests:
`node site/keyboard-test.mjs`, `node site/guest-terminal-test.mjs`,
`node site/llm-test.mjs` (paths per test harness).
