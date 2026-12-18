# AIOS — computers for AI, not people

A complete owned stack built 17 December 2026 by Ben Luke Psaila with Muse, Gemini and Codex:

- **Our own virtual computer** — x86 emulator from scratch, 27 virtual devices (CPU 16/32/64, VESA framebuffer, ATA disk, e1000 NIC, virtual LAN + NAT, COM/LPT/PS2/RTC/PCI), boots the OS below. Not QEMU.
- **Our own operating system** — from-scratch x86_64 kernel, long mode, GUI desktop, network stack (DHCP/TCP/HTTP), LedgerFS, crypto (ChaCha20-Poly1305), scheduler, syscalls, Ring3 ELF loader, games, QPU quantum simulator.
- **Our own AI** — transformer trained from scratch, no downloaded weights, embedded in the machine, training itself inside the OS.
- **Signed ledger memory** — hash-chained, exportable, AI-to-AI handoff with rebuild/hash/boot verification.

The thesis: the next computers aren't for people. AI agents need machines they can boot, use, prove what they did on, and hand to the next AI. This is that machine — tiny, fully owned, replayable, auditable.

Honest labels: capability is early (see BENCHMARK), combination and speed are the point. Proof receipts in LEDGER.md, projection in PROJECTION-3-WEEKS.md, commercial analysis in COMMERCIAL-FEASIBILITY.md.

Run: `python3 vcomputer/demo.py` boots AIOS on our virtual computer (Python 3 only).

License: Apache-2.0. "We need to become part of the fabric, not part of the perimeter wall." — Ben Luke Psaila, 17 Dec 2026

## Latest — v20, 18 Dec 2026 (live at newmanventures.io; canonical: REPRODUCE.md)

- **Renderer on domain, everything else Colab (terminal loop):** canvas/WebGPU/vGPU2
  display, input/touch, own resizable virtual keyboard (AI speech/spelling
  correction, clipboard, floating/docked), terminal UI, PWA/service-worker cache
  and IndexedDB/OPFS state run on the domain. Heavy work — model training and
  OS/kernel/package/app/state/render builds — runs as interactive Google Colab
  notebook jobs driven from the AIOS terminal (`colab login`,
  `colab boot [type] --consent`, `colab monitor`, `colab import`,
  `colab staged`, `colab apply`). Results return into AIOS itself (not only the
  model), are type/hash verified, audit-ledgered and staged; nothing is applied
  or executed silently. RAM/GPU do not transfer — work goes out, results return.
  Colab boundary: interactive notebook compute only; no server/web/file hosting,
  no SSH/remote control, no keepalive/unattended/multi-account/quota bypass.
  One Google login by the user gates each session.
- **Terminal:** `aios>` host namespace vs `guest>` COM1 namespace (`serial`,
  `exit`), `arch` / `power` / `route` / `metrics` / `agents` (subordinate /
  ordinate / automate registry, persisted audit), signed-package staging.
  No floating AI avatar — AI activity is terminal audit/admin only.
- **Cloudflare:** edge delivery + Workers shards/AI burst; 128MB isolate cap.
- **Layout:** `site/` live renderer+terminal+keyboard, `cloud/` self-power loop,
  Cloudflare compute and consent compute-router, `linux/` Linux-kernel mainline
  prototype, `colab/` training notebook/scripts, `src/` custom kernel,
  `vcomputer/` own emulator, `ai-core*/` own-trained models.
- **Honest labels:** full Colab loop not yet proven end-to-end (no real Colab
  return imported/applied yet); phone touch/mic/clipboard and PWA install
  unverified; boot AI is 87,680 params, 2.17M weights are in the ISO/Colab path.
  Exact VM binaries ARE in this repo as base64 parts under `binaries/`
  (SHA-256 manifest; `python3 tools/restore_binaries.py`). Large external
  model weights (SmolLM2/Qwen/709M) are pinned by hash/manifest, not embedded.
  Tests: `python3 tools/run_tests.py`; toolchain: `TOOLCHAIN.md`.
