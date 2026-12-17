# Architecture — AIOS v1 (exceptionalism edition)
## Ours from scratch
BIOS bootloader (VESA mode pick 1280x1024/1024x768/800x600), C17 kernel
(src/kernel.c shell/programs, base.c serial/ledger/memory/IDT/PS2,
gui.c compositor, net.c e1000+ARP/IPv4/ICMP/UDP/DHCP/DNS/TCP/HTTP+proxy,
disk.c ATA PIO + LedgerFS-lite + filesystem, ai.c ai-core wrap +
self-training MLP backprop), bytecode VM + in-OS assembler, ISO writer.
No Linux, no borrowed kernel code.
## Borrowed/tooling (honest)
GCC/binutils, SeaBIOS/VESA firmware, DejaVu font glyphs (open licence,
rendered to alpha bitmaps by tools/make_font.py), ai-core transformer
weights trained by the ai-core track (own weights, int8 embedded).
Gemini design input: GEMINI-ARCHITECTURE.md.
## GUI (headline)
Backbuffer compositor, alpha glass windows, aurora wallpaper, 4 themes +
4 accents persisted, bottom glass dock with drawn icons + hover labels,
top bar, widgets (RTC clock, AI training loss sparkline, network/system),
drag/focus/close/minimise, open animations, real typography.
vs v0: 800x600 flat retro windows/3x5 font -> 1280x1024 glass desktop.
## Network
e1000 polling driver, DHCP/DNS/ICMP/TCP/HTTP client, browser window,
network toggle persisted, connections ledger-logged. Direct guest DNS
blocked by sandbox egress (proxy-only); HTTP proxy support built in and
labelled in UI when used. No credentials embedded.
## AI
ai-core byte transformer (87,680 params, int8 weights in ISO) answers in
AI window + serial. Self-training MLP char LM (24,768 params) trains
inside OS with backprop, loss receipted, weights persisted to disk and
reloaded. Tiny models, honest limits in UI. AI does not control the OS;
sum100 was created by asmfull, not the AI.
## Persistence/filesystem
ATA state disk: superblock (boot count, theme/accent/net), hash-chained
ledger, trained weights, editor, user program, filesystem directory +
extents (create/list/read/write/delete/mkdir, seeded README/programs).
## Gaps
Ring3 ELF/syscalls, TLS, UEFI, USB, sound, SMP, scheduler/preemption,
window resize, real-hardware proof.
