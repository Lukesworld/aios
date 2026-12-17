# Gemini OS architecture — 17 Dec 2026 04:17 AWST
Chat: https://gemini.google.com/app/b797a5e731fbf8b4. Summary by Muse, not verbatim. Proposed name: AetherOS / aether-kern (Ben to confirm).

- Kernel: unikernel-inspired hybrid exokernel, Ring0 core (frames, PML4, interrupts, COM1, VGA/FB, virtio-blk), Ring3 isolated tasks, fixed 16-syscall ABI.
- Language: C17 freestanding + NASM/asm; Go runtime fights bare metal, Rust toolchain friction, Zig pre-1.0 churn.
- Boot: Limine or Multiboot2/GRUB hybrid BIOS/UEFI ISO, straight to long mode with HHDM/memmap/framebuffer/initrd; custom bootloader only MBR+stage2 if pure.
- Drivers: serial 16550 COM1 IRQ4, VGA text 0xB8000, PS/2 IRQ1, PIT/TSC, virtio-blk.
- FS: LedgerFS flat extent on virtio-blk state.img + ISO seed initrd tar; superblock/program table/append-only ledger blocks/program extents. No FAT/ext2.
- Programs: static ELF64 PIE, libaether crt0+syscalls, loader maps PT_LOAD user PML4, 64KiB stack, iretq Ring3; in-OS tinyasm/bytecode VM for authoring inside OS.
- AI protocol AESP/1: dual-plane console, VGA/PS2 human tty0, COM1 framed JSON (0x1E prefix) exec/put_prog, replies exit/stdout/tsc/ledger_seq/hash.
- Ledger: SHA256+SHA3+Ed25519 Monocypher in kernel; every mutation hash-chained prev_hash||seq||tsc||actor||payload, written LedgerFS, kernel head register.
- Attack on Muse v0: embedded programs = amnesia; missing ISR0-31/IST = triple-fault blindness; custom bootloader before serial = blind debugging; shared shell mixes human/AI I/O; Ring0 programs hang OS.
- Build order: boot+COM1+exception dumper -> PMM/paging/heap -> VGA/PS2/serial dual console -> Ring3 ELF+timer -> virtio-blk+LedgerFS+crypto -> qpu12 port + tinyasm.
- Handoff AETHER-HANDOFF/1: src tar + ISO + state.img + HANDOFF.json; rebuild determinism hash check; headless QEMU verify_handoff.py smoke gate (boot_ready, ledger_verify, qpu12 self-test, put_prog persistence across reboot); max 2 subsystems/turn; seal ledger; emit HANDOFF.json v+1.
- GUI (Ben 04:17): framebuffer from Limine/GOP, desktop/window manager staged after console/serial core; mouse PS/2.
