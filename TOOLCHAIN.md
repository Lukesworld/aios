# Toolchain (pinned/recorded)
Canonical v20 build environment recorded 18 Dec 2026:
- Python 3.12.3, Node v24.22.1
- GCC 13.3.0 (Ubuntu 13.3.0-6ubuntu2~24.04.1), GNU ld/binutils 2.42
- Clang 23.1.8 (wasm32 track; exact build may vary — WASM hash is the receipt)
- Pillow 10.2.0 (requirements-dev.txt), DejaVu fonts (AIOS_FONT_DIR override)
- QEMU optional only (AIOS_QEMU_ROOT override); never required for package
CI (.github/workflows/ci.yml) pins ubuntu-24.04, Python 3.12, Node 24 and
installs requirements-dev.txt. Byte-identical rebuilds across other
toolchains are UNVERIFIED; binaries/MANIFEST.json hashes are authoritative.
