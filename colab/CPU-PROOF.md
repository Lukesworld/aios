# AIOS CPU compute proof with the official Colab CLI

The first proof runs AIOS's published x86 VM on a **Colab CPU** runtime,
boots it twice, writes a marker to its state disk, recovers that marker after
a fresh boot, then downloads the disk and a SHA-256 receipt. The webpage is
not involved in compute. This is a batch proof; it does not claim a live
remote desktop or GPU acceleration of the x86 emulator.

The input hashes are pinned to the public 17 December 2026 build recorded
in `site/metrics-2026-12-17.json`. If the website changes an asset, the run
stops before executing it. The state disk returned by the first boot is
verified after download and can be used to restart the guest later.

On a trusted Linux or macOS host with Python 3.12+ and the official
`google-colab-cli` installed, run:

```sh
python3 host/aios-colab-cpu.py
```

The CLI may request one Google OAuth sign-in on its first use. It creates a
CPU runtime, sends `colab/boot_cpu.py` with `colab exec -f`, retrieves
`receipt.json` and `restored-state.img`, verifies them, and stops the runtime.
`--existing NAME` reuses a CLI session and leaves it running. `--keep` leaves
a newly started runtime running. Both flags are optional.

The published guest image is a dependency: `guest.img`, `state.img`, and
`vcomputer.wasm` are not committed to Git. This proof checks their bytes
against a known manifest; a full source-to-boot reproduction will also need
the missing guest build inputs and compiled artifact pipeline in Git.

## What remains for a renderer-only domain

The domain needs an authenticated live input/frame protocol and an AIOS
session process with regular disk checkpoints. The current
`cloud/cloudflare-compute/worker.js` is a prototype: it sends coordinates
without pixel payload, does not restore its machine checkpoint, and routes
all default clients to one named session. Do not deploy it as a public live
desktop. This Colab batch proof is a prerequisite for measuring remote CPU
boot and recovery, not a claim that the streaming path is already working.

Colab resource availability and session length are dynamic; Google's free
plan also restricts remote desktop and using a different web interface as
the primary runtime UI. Those constraints must be checked before making
Colab the live desktop host. Reference:
https://research.google.com/colaboratory/faq.html and
https://github.com/googlecolab/google-colab-cli .
