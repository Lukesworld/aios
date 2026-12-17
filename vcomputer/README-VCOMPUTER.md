# AIOS VComputer v1 — our own virtual computer

Ben's directive: *"You've built the operating system, can you now build a
virtual computer to host that operating system?"* — then *"virtual
EVERYTHING — virtual ports, virtual internet access, full machine."*

This is **not QEMU and not a wrapper**. It is an x86 emulator written
from scratch in Python (stdlib only, no dependencies), with virtual
devices, built specifically to host AIOS. The separate QEMU host layer
lives in `../host/`; this is the machine itself.

## Proven: AIOS boots on it

Guest: AIOS v1 `boot.img` snapshot (boot sector + kernel, SHA in
`guest/`), loaded El-Torito-style at 0x7C00. Serial receipt:

```
AIOS v1 BOOT exceptionalism edition
from-scratch x86_64 kernel, long mode, identity paging 4GiB
session=... (ephemeral, no baked key)
disk: ATA state sectors=2048
state disk: fresh, formatted LedgerFS-lite
ai-core transformer: loaded int8 weights bytes=87832 params=87680
net: e1000 MAC 52:54:00:12:34:56 link up
DHCP offer 10.0.2.15 from 10.0.2.2
DHCP lease ip=10.0.2.15 mask=255.255.255.0 gw=10.0.2.2 dns=10.0.2.3
```

That path exercises: 16-bit boot sector → VESA BIOS int 10h → A20 →
GDT → protected mode → kernel copy to 1 MiB → page tables → PAE/EFER →
**long mode** → kernel entry → BSS zero → SSE enable → kmain → IDT/PIC/
PIT interrupts → ATA IDENTIFY + LedgerFS state → ai-core transformer
load (87,680 params) → PCI enumeration → e1000 init → DHCP over the
virtual LAN. **PROVEN** by serial log (`tests/aios-shell-run.log`).

Honest stopping point: after DHCP the kernel draws the GUI desktop.
Its per-pixel wallpaper/compositor is tens of millions of guest
instructions; at ~140k insns/s (Python interpreter) reaching the
`READY / AIOS>` shell prompt takes minutes, not seconds. The shell
session run is recorded in `tests/aios-shell-long.log`. Speed, not
correctness, is the current wall. Framebuffer dump:
`tests/aios-fb.ppm` (blank until first blit completes).

## Architecture

- `vcomputer.py` — CPU core + memory + BIOS + port IO + monitor CLI.
  x86 subset across 16/32/64-bit: prefixes/REX, ModRM/SIB/RIP-relative,
  ALU/shift/mul/div, string ops (fast rep movs/stos), far jumps with
  mode transition (16→32→64 via GDT descriptors), CR/MSR, CPUID, RDTSC,
  CMOV/SETcc/BT/CMPXCHG/XADD/SHLD/SHRD, SSE moves + scalar/packed float
  + integer lane ops, interrupt delivery via guest IDT (timer/keyboard).
  Unsupported opcodes stop with exact address + bytes — never silently
  mis-executed.
- `e1000.py` — Intel e1000 NIC (PCI BAR MMIO, RX/TX descriptor rings)
  plus a **self-serving virtual LAN**: DHCP server, ARP, ICMP echo,
  DNS, and an HTTP server at 10.0.2.100, all inside the machine.
  **NAT to the real internet** via host sockets: guest TCP to external
  IPs is relayed; DNS forwarding attempted with virtual fallback;
  configurable host→guest port forwarding (listen + SYN inject).
  In this VM, NAT TCP connect to 1.1.1.1:80 succeeded but the relay was
  reset by peer and UDP DNS forward is egress-blocked — host network
  policy, not emulator logic; virtual LAN fallback kept the guest online.
- `devices.py` — the full device map with honest status labels.
- `monitor.py` — clean console: device map, boot, machine/network/
  display summary. One surface, no clutter.

## Device map (virtual everything)

Run `python3 monitor.py --devices`. Summary: CPU/RAM/ROM-BIOS,
COM1–4, LPT1, PS/2 keyboard+mouse, VGA/VESA framebuffer (1280×1024×32,
`--vesa 800x600` to offer smaller), ATA disk + ATAPI CD stub, e1000 +
virtual LAN + NAT + port forwarding, PIT, RTC/CMOS, PIC×2, local APIC
+ IOAPIC register stubs, PCI bus with 7 enumerated devices
(host/VGA/USB/e1000/audio/ISA/ATA), USB UHCI stub, AC97 audio stub,
ACPI power (shutdown write stops the VM), loopback test port.
**STUB** means inert-but-sane registers; nothing pretends to work.

## Run it

```sh
python3 monitor.py --devices
python3 vcomputer.py guest/aios-boot2.img --vesa 800x600 \
    --serial-in 'help\nnet status\n' --ppm tests/aios-fb.ppm --time 300
python3 tests/test_vcomputer.py   # 19 guest/device tests
```

## Tests — PROVEN 19/19

Hand-written guest programs (GNU as, 16-bit) + device unit tests:
COM1/COM2/LPT output, VESA mode + LFB info, ATA sector write/read/
persist, PS/2 keyboard queue, RTC BCD, PCI enumeration of 7 devices,
loopback NIC port, APIC version/EOI, USB/audio stub registers, ACPI
power-off, e1000 TX→virtual-LAN DHCP offer→RX descriptor DD + frame
checks. Receipt: `tests/test_vcomputer.py` output, exit 0.

Bugs found by booting AIOS and fixed (each was a real emulator bug):
16-bit addressing size, imm32 sign-extension in 64-bit ALU, ENDBR64,
SSE movq/punpck, SHLD, RIP-relative+immediate length, F6 testb
absolute-vs-RIP-relative, bare-REX byte-register decoding (%dil).

## Roadmap to full hosting

1. **Speed** (the wall): decode cache / basic-block translation, or a
   C core behind the same device model. Target ≥5M insns/s so GUI
   draw + shell are interactive. Guest RAM ≥64 MiB already (AIOS
   backbuffer lives at 32–45 MiB).
2. Shell session receipts: help/net/ping/http/qpu12/ai/ledger over
   serial; framebuffer screenshot of the modern desktop.
3. Mouse packet injection + IRQ12; keyboard IRQ1 end-to-end in GUI.
4. e1000 interrupt mode (currently polling, which AIOS uses anyway);
   NAT relay hardening + UDP NAT; port-forward bidirectional relay.
5. ATAPI CD boot (El Torito from virtual CD, not just loaded image);
   ATA DMA; USB mass-storage/HID behind the UHCI stub; AC97 PCM out.
6. APIC timer + IOAPIC routing for SMP guests; ACPI tables (RSDP/FADT)
   so guests can discover power management properly.
7. Snapshot/restore of full machine state; deterministic replay from
   serial+keyboard input log — the ledger handoff between AIs, at
   machine level.
8. Self-hosting tier: AIOS containing VComputer running AIOS nested.

## Proof labels

- PROVEN: AIOS boot path to DHCP lease (serial log), 19/19 tests,
  PCI enumeration, e1000/DHCP packet path, NAT TCP connect.
- PARTIAL: mouse, PIT, PIC, port forwarding, NAT relay (host-blocked).
- STUB: ATAPI CD, APIC/IOAPIC, USB, audio, ACPI tables.
- UNVERIFIED: interactive shell session + GUI screenshot (speed wall;
  long run recorded separately), real-internet HTTP from guest.
