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

## Canonical release/build matrix (v20)
| Track | Canonical source | Artifact | Proof |
|---|---|---|---|
| Live site/VM v20 | `site/` + `site/wasm-track/vcomputer.c` | newmanventures.io, SW `aios-v20` | deploy receipt 18 Dec 2026; phone UNVERIFIED |
| Guest OS | `src/` via `./build-v2.sh` | `build/v2/boot.img`, `build/aios-v2.iso`, `build/state-v2.img` | CI build; exact binaries in `binaries/` |
| Exact VM binaries | `binaries/` base64 parts + `MANIFEST.json` | guest/state/WASM/snapshot/icons/weights/ISO | `tools/restore_binaries.py` SHA-256 |
| Python emulator | `vcomputer/` | correctness reference | shared boot tests vs WASM: UNVERIFIED |
| Cloudflare DO session | `cloud/cloudflare-compute/` | prototype, not deployed | restore=disk cold-boot; CPU-state export absent |
| Models | `ai-core*/`, `models/`, `site/open-weights/` | SmolLM2 lazy pinned; Qwen adapter Drive | benchmark UNVERIFIED |
Older v1/v2/ledger docs are historical; this file + README "Latest" win on conflict.
Tests: `python3 tools/run_tests.py` (portable) / `--build` (guest build).
Toolchain: `TOOLCHAIN.md`. Assets: `tools/make_asset_manifest.py` ->
`site/asset-manifest.json`; `?h=<sha256prefix>` URLs are immutable-cached,
HTML/SW revalidate. WASM loader: streaming compile + buffered fallback.
`site/vm-worker.js` is opt-in off-main-thread execution, browser/phone UNVERIFIED;
default remains main-thread. Large artifacts belong in static/R2 hosting,
not base64 KV (migration not deployed).
