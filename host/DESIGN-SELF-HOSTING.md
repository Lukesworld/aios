# AIOS self-hosting — design and honest feasibility tiers

Ben's question (17 Dec 2026): can the outer QEMU be self-running,
self-serving — and eventually can AIOS host itself?

## Tier 0 — DONE in this prototype (outer host, host OS runs it)
`aios-host.py` (stdlib Python) launches QEMU headless with the AIOS ISO +
persistent state disk, controls the guest serial shell over a Unix socket,
serves a localhost-only status page + JSON API (`/status`, `/ledger`,
`POST /command` allowlisted, `POST /snapshot`), health-monitors the guest
and auto-restarts it on crash/halt (bounded, default 5), snapshots the
state disk with SHA-256 manifests before restarts and on start/stop.
This is "self-running, self-serving" at the outer layer: boot it once,
it keeps AIOS alive and answers for it. It is NOT AIOS hosting itself —
a Linux/Windows host + QEMU still do the work underneath.

## Tier 1 — AIOS serves itself over its own network (weeks, feasible)
AIOS already has e1000 + DHCP + TCP + HTTP client. Add an in-OS HTTP
*server*: serve `/status`, ledger export, and its own ISO/state image for
download/update from inside the guest. Then another AI (or Ben) can fetch
the machine from the machine. Needs: TCP listen/accept in net.c, a small
HTTP responder, ISO bytes readable from the CD (ATAPI read) or embedded.
No emulator needed. This is the cheapest true "self-serving" step.

## Tier 2 — In-OS compiler rebuilds the kernel (months, hard but real)
Self-hosting in the classic sense: AIOS contains its own assembler
(`asmfull` exists) → grow to a C-subset compiler (tinycc-class, ~10-30k
lines) → compile kernel.c inside AIOS → write new ISO to state disk →
reboot into it. Feasible in stages: assembler first (done, toy scale),
then a single-file C subset, then self-compile proof (compiler compiles
itself, hash-stable). This is how real OSes bootstrapped; it is a
multi-month project at our scale, not a weekend feature.

## Tier 3 — In-OS x86 emulator runs AIOS nested (months+, research-grade)
Write an x86-64 emulator subset inside AIOS sufficient to boot AIOS
itself (real mode → long mode, VESA, ATA, e1000, PS/2). Emulating the
full boot path is the hard part; a subset that runs the kernel's
protected/long-mode code with stubbed devices is more tractable but
still large (instruction decode, paging, interrupts). Performance under
interpretation: 10-100x slowdown; the self-training AI inside a nested
AIOS would crawl. Honest label: possible, impressive, low practical
value until Tier 1-2 exist. QEMU itself is ~2M lines; nobody rewrites
it inside a hobby OS quickly.

## Tier 4 — Bare metal, no QEMU at all (the real endgame)
The ISO needs no QEMU on real hardware: El Torito BIOS boot from CD/USB
on a real PC. Gaps: UEFI boot (most modern PCs default to UEFI; needs a
UEFI bootloader + GOP framebuffer driver instead of VESA/BIOS), real
NIC/storage drivers beyond e1000/ATA (NVMe, AHCI, Wi-Fi are each large),
ACPI/APIC, USB HID. BIOS/CSM machines and VMs boot today in principle
(UNVERIFIED on real hardware — QEMU/SeaBIOS only so far).

## Recommendation order
1. Tier 0 host (done) + portable bundle so anyone boots in one command.
2. Tier 1 in-OS HTTP server serving status/ledger/own ISO.
3. UEFI bootloader (unlocks real modern PCs) in parallel with Tier 2
   assembler→compiler growth.
4. Tier 3 nested emulator only as a deliberate research project.
