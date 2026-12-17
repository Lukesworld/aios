"""Virtual device map for AIOS VComputer — every port virtual.

Implemented: COM1-4, LPT1, PS/2, PIT, RTC/CMOS, PIC, ATA primary,
PCI bus (host/VGA/USB/e1000/audio/ISA/ATA), APIC+IOAPIC register stubs,
USB UHCI register stub, AC97 audio stub, ACPI PM/power stub, VGA regs.
Stubs are labelled STUB in DEVICE_MAP and behave as inert hardware:
reads return sane idle values, writes are recorded, nothing pretends
to do work it does not do.
"""
DEVICE_MAP = [
 # name, interface, status
 ("CPU x86 16/32/64 subset", "core", "IMPLEMENTED (subset, see README)"),
 ("RAM 64MiB default", "memory", "IMPLEMENTED"),
 ("ROM/BIOS int10/13/16/1A", "0xF0000 stub", "IMPLEMENTED (VESA/disk/kbd/time)"),
 ("COM1 serial", "0x3F8 IRQ4", "IMPLEMENTED"),
 ("COM2 serial", "0x2F8 IRQ3", "IMPLEMENTED (buffered)"),
 ("COM3 serial", "0x3E8 IRQ4", "IMPLEMENTED (buffered)"),
 ("COM4 serial", "0x2E8 IRQ3", "IMPLEMENTED (buffered)"),
 ("LPT1 parallel", "0x378", "IMPLEMENTED (capture buffer)"),
 ("PS/2 keyboard", "0x60/0x64 IRQ1", "IMPLEMENTED (queue)"),
 ("PS/2 mouse", "0x60/0x64 IRQ12", "PARTIAL (ACK/config, packet queue)"),
 ("VGA/VESA framebuffer", "int10 + 0xFD000000", "IMPLEMENTED (1280x1024x32 max)"),
 ("ATA primary disk", "0x1F0 IRQ14", "IMPLEMENTED (PIO LBA28 R/W/IDENTIFY)"),
 ("ATA secondary / ATAPI CD", "0x170 IRQ15", "STUB (IDENTIFY packet device)"),
 ("e1000 NIC", "PCI 00:03.0 BAR 0xFEBC0000", "IMPLEMENTED (RX/TX rings)"),
 ("Virtual LAN DHCP/ARP/ICMP/DNS/HTTP", "10.0.2.0/24", "IMPLEMENTED (self-serving)"),
 ("NAT to real internet", "host sockets", "IMPLEMENTED (TCP relay, DNS forward; host network permitting)"),
 ("Port forwarding host->guest", "configurable", "PARTIAL (TCP listen + SYN inject)"),
 ("PIT timer", "0x40-0x43 IRQ0", "PARTIAL (tick IRQ, reload recorded)"),
 ("RTC/CMOS", "0x70/0x71", "IMPLEMENTED (host time, BCD)"),
 ("PIC 8259 x2", "0x20/0xA0", "PARTIAL (mask + IRQ delivery)"),
 ("Local APIC", "0xFEE00000", "STUB (ID/version/EOI registers)"),
 ("IOAPIC", "0xFEC00000", "STUB (ID/version/redirection regs)"),
 ("PCI bus", "0xCF8/0xCFC", "IMPLEMENTED (7 devices enumerated)"),
 ("USB UHCI host", "PCI 00:02.0 IO 0xC000", "STUB (command/status registers)"),
 ("AC97 audio", "PCI 00:04.0 IO 0xC100", "STUB (mixer registers, silent)"),
 ("ACPI PM / power", "0x604, 0xB004", "STUB (shutdown write stops VM)"),
 ("Loopback NIC test port", "0x300/0x301", "IMPLEMENTED"),
]
PCI_DEVICES = {
 0:(0x8086,0x1237,0x0600,0),        # host bridge
 1:(0x1234,0x1111,0x0300,0xFD000000),# VGA
 2:(0x8086,0x7020,0x0C03,0xC001),   # USB UHCI
 3:(0x8086,0x100E,0x0200,0xFEBC0000),# e1000
 4:(0x8086,0x2415,0x0401,0xC101),   # AC97 audio
 5:(0x8086,0x7000,0x0601,0),        # ISA bridge
 6:(0x8086,0x7010,0x0101,0),        # ATA controller
}
COM_PORTS = {0x3F8:0, 0x2F8:1, 0x3E8:2, 0x2E8:3}
