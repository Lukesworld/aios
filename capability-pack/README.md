# AIOS capability pack — 30-minute doubling sprint, 17 Dec 2026

All modules freestanding C, host-proven with test receipts, ready to integrate
into v2 ISO. `src/gui.c`, `ai-core*`, `vcomputer` untouched (other agents).

| Module | Capability | Proof |
|---|---|---|
| `crypto-http/` | ChaCha20-Poly1305 AEAD, HMAC/HKDF-SHA256 + in-OS HTTP server (status/ledger/health, self-serving tier 1) | 21/21 crypto vectors (RFC 8439/4231/5869), 14/14 HTTP mock-TCP, exit 0 |
| `kernel/` | Round-robin scheduler, capability-gated syscalls, Ring3 ELF64 loader (W^X) | 15/15 tests, real ELF parsed/loaded, exit 0 |
| `games-qpu/` | Snake, calculator, paint, music synth (WAV), QPU 20-qubit Grover | 55/55 tests, 5 screenshots inspected, bench table |

QPU honest bench (full Grover run): 12q 7,650 shots/sec 64KiB · 16q 66.6/sec
1MiB · 20q 0.94/sec 16MiB, p(marked) ~1.0 all sizes. Exponential wall is real.

Integration order for v2: kernel sched/elf → crypto → httpd (needs net.c TCP
server side, exact spec in crypto-http/README) → games windows 11-14 → QPU20
(buffer placement). Each subdir README has file lists, build lines, shell
commands, UNVERIFIED items. Nothing here is in-OS proven yet — host-proven,
integration-ready.
