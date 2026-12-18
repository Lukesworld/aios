# Ledger — AIOS (from-scratch OS track)
## Intent
Ben 17 Dec 2026: full new OS from scratch (not Linux), Muse<->Gemini virtual
computer, bootable ISO, modern individualized GUI, programs, own AI that
trains itself inside its own machine, network/internet, persistence.
"I don't want minimalism. I want exceptionalism." Main goal/project.
## v1 artefacts (17 Dec 2026)
- build/aios-v1.iso 284,672 B SHA256 2bfb3822d1bffdeed9731c36e9466aa9d39b420520eb20c173140f5d78edb111 — PROVEN bootable QEMU
- build/kernel.bin 233,920 B SHA256 5af2aeac0c2ac8565213dd745b1502ea7e2d669e71c7d5b9e89d09c9098585a7
- build/state.img 1,048,576 B blank state disk (formats on first boot) SHA256 30e14955ebf1352266dc2ff8067e68104607e750abb9d3b36582b8af909fcb58
- build/aios-v1-desktop.png 1280x1024 screenshot SHA256 f3aeeb3a0cdbaa0f5e90630510606c2c90bea1c5ed26e7cfcad07ebb91c38922 — PROVEN GUI, visually inspected
- build/boot-log-v1.txt verify log SHA256 ee179785eb4b34f9255c62788e337abfbd2c51d65d49b617355e49d9eeb035fe
- v0 preserved: build/aios-v0.iso 71,680 B, build/aios-desktop.png 800x600
## Proof (tools/verify_v1.py, QEMU 8.2.2 user-net + ATA state disk)
PASS: boot READY, GUI 1280x1024, DHCP 10.0.2.15, ping gateway,
HTTP host page over own TCP, real example.com page via labelled HTTP
proxy relay (host proxy; guest direct egress blocked by sandbox),
self-training loss 3.039 -> 2.101 (20k steps in-OS), ai-core answer,
asmfull sum100=5050, filesystem write/mkdir/delete, reboot persistence
(ledger marker, weights loaded, program, note.txt, editor.txt, theme),
mouse click injection opens Browser.
FAIL/UNVERIFIED: direct DNS resolution — query proven correct on wire
(pcap), slirp returns ICMP unreachable, sandbox egress proxy-only;
real-hardware boot; Ring3 ELF loader (bytecode VM isolation instead).
## Attribution honesty
sum100 program was created by asmfull (assembler path), NOT by the AI.
AI self-trains (MLP) and generates/answers (ai-core transformer) only;
it does not control the computer.
## Next
Ring3 ELF + syscalls, virtio drivers, UEFI/GOP, TLS/https, window
resize, larger self-training, Gemini v2 iteration via HANDOFF.json.

## v2 refined + capability pack — 17 Dec 2026 (sprint, deadline 05:36 AWST)
Jobs UX: single focused stage (overlap impossible), maximise/snap,
welcome onboarding, command palette, notifications, Perth AWST clock,
word-wrap everywhere, Files preview, Settings cards, clean terminal.
Media: in-OS BMP/PNG(inflate)/JPEG-baseline decoders (host-verified vs
PIL: JPEG MAE 0.47, PNG/BMP exact), Photos zoom/slideshow/wallpaper,
MJPEG video play/pause/seek (measured ~3fps QEMU TCG full redraw).
Capability pack integrated: ChaCha20-Poly1305 AEAD+HMAC (crypto),
HTTP server serve /status /ledger live via hostfwd (net.c TCP server),
scheduler+capability syscalls (ps), ELF64 loader W^X (elf; Ring3 iretq
UNVERIFIED), Snake/Calc/Paint/Synth windows, statevector Grover qpu20
in-OS cap 16q (20q host-proven). Verify: tools/verify_v2.py QEMU.
AI core v2 (2,176,640 params) whole weights on ISO: AIWEIGHTS file in
ISO9660, kernel ATAPI+ISO9660 loader at boot (El Torito load caps big
boot images, so not in boot image). Boot log: ai weights loaded from
ISO file bytes=2176984, params=2176640. Answer ~13s QEMU TCG, greedy,
undertrained at embed time (garble) - rebuild re-embeds latest weights.
