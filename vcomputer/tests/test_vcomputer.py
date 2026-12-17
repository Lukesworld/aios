#!/usr/bin/env python3
"""VComputer tests: hand-written guest programs + device checks. Receipts printed."""
import os, subprocess, sys, tempfile
sys.path.insert(0, os.path.join(os.path.dirname(__file__),'..'))
from vcomputer import Machine, Stop

def assemble(src):
    with tempfile.TemporaryDirectory() as d:
        open(f'{d}/g.S','w').write(src)
        subprocess.run(['as','--32','-o',f'{d}/g.o',f'{d}/g.S'],check=True)
        subprocess.run(['ld','-m','elf_i386','-Ttext','0x7c00','-o',f'{d}/g.elf',f'{d}/g.o'],check=True)
        subprocess.run(['objcopy','-O','binary',f'{d}/g.elf',f'{d}/g.bin'],check=True)
        return open(f'{d}/g.bin','rb').read()

def run_guest(src, setup=None, max_insns=200000):
    m = Machine(disk=bytearray(64*512))
    m.load(0x7c00, assemble(src))
    if setup: setup(m)
    m.run(max_insns=max_insns, time_limit=10)
    return m

PASS=[]; FAIL=[]
def check(name, cond, detail=''):
    (PASS if cond else FAIL).append(name)
    print(('PASS' if cond else 'FAIL'), name, detail)

HDR = ".code16\n.global _start\n_start:\n cli\n xorw %ax,%ax\n movw %ax,%ds\n movw %ax,%es\n movw %ax,%ss\n movw $0x7c00,%sp\n"

# 1 serial COM1+COM2+LPT
m = run_guest(HDR+"""
 movb $'H',%al; movw $0x3f8,%dx; outb %al,%dx
 movb $'i',%al; outb %al,%dx
 movb $'2',%al; movw $0x2f8,%dx; outb %al,%dx
 movb $'L',%al; movw $0x378,%dx; outb %al,%dx
 hlt
""")
check('serial COM1', bytes(m.serial_out)==b'Hi', repr(bytes(m.serial_out)))
check('serial COM2', bytes(m.com_out[1])==b'2')
check('parallel LPT', bytes(m.lpt_out)==b'L')

# 2 VESA framebuffer draw
m = run_guest(HDR+"""
 movw $0x6000,%di; movw $0x115,%cx; movw $0x4f01,%ax; int $0x10
 movw $0x4115,%bx; movw $0x4f02,%ax; int $0x10
 movl 0x6028,%eax
 movb $'V',%al; movw $0x3f8,%dx; outb %al,%dx
 hlt
""")
check('VESA mode set', m.vesa_mode==0x115, hex(m.vesa_mode or 0))
check('VESA info LFB', m.rd(0x6028,4)==0xFD000000, hex(m.rd(0x6028,4)))

# 3 ATA write then read sector 5
m = run_guest(HDR+"""
 movw $0x1f6,%dx; movb $0xe0,%al; outb %al,%dx
 movw $0x1f2,%dx; movb $1,%al; outb %al,%dx
 movw $0x1f3,%dx; movb $5,%al; outb %al,%dx
 movw $0x1f4,%dx; xorb %al,%al; outb %al,%dx
 movw $0x1f5,%dx; outb %al,%dx
 movw $0x1f7,%dx; movb $0x30,%al; outb %al,%dx
 movw $0x1f0,%dx; movw $512,%cx
1: movb $0xA5,%al; outb %al,%dx; loop 1b
 movw $0x1f6,%dx; movb $0xe0,%al; outb %al,%dx
 movw $0x1f2,%dx; movb $1,%al; outb %al,%dx
 movw $0x1f3,%dx; movb $5,%al; outb %al,%dx
 movw $0x1f4,%dx; xorb %al,%al; outb %al,%dx
 movw $0x1f5,%dx; outb %al,%dx
 movw $0x1f7,%dx; movb $0x20,%al; outb %al,%dx
 movw $0x1f0,%dx; inb %dx,%al
 movw $0x3f8,%dx; outb %al,%dx
 hlt
""")
check('ATA write/read', bytes(m.serial_out)==b'\xa5', repr(bytes(m.serial_out)))
check('ATA disk persisted', m.disk[5*512]==0xA5)

# 4 keyboard queue + PIT/RTC ports
m = run_guest(HDR+"""
 movw $0x64,%dx; inb %dx,%al
 movw $0x3f8,%dx; outb %al,%dx
 movw $0x60,%dx; inb %dx,%al
 movw $0x3f8,%dx; outb %al,%dx
 movb $4,%al; movw $0x70,%dx; outb %al,%dx
 movw $0x71,%dx; inb %dx,%al
 movw $0x3f8,%dx; outb %al,%dx
 hlt
""", setup=lambda m: m.kbd.append(0x1E))
check('PS/2 keyboard queue', m.serial_out[0]==1 and m.serial_out[1]==0x1E, m.serial_out.hex())
check('RTC hour BCD sane', (m.serial_out[2]&0xF)<=9 and (m.serial_out[2]>>4)<=2, hex(m.serial_out[2]))

# 5 PCI enumeration + loopback NIC port
m = Machine()
ids=[]
for dev in range(7):
    m.port_out(0xCF8,0x80000000|(dev<<11),4); ids.append(m.port_in(0xCFC,4)&0xFFFF)
check('PCI enumeration 7 devices', ids==[0x8086,0x1234,0x8086,0x8086,0x8086,0x8086,0x8086], ids)
m.port_out(0x301,0x42,1)
check('loopback NIC port', m.port_in(0x300,1)==1 and m.port_in(0x301,1)==0x42)

# 6 APIC/IOAPIC/USB/audio/ACPI stubs
check('APIC version', m.rd(0xFEE00030,4)==0x00050014)
m.wr(0xFEE000B0,0,4); check('APIC EOI write', True)
m.port_out(0xC000,0x01,1); check('USB UHCI stub reg', m.port_in(0xC000,1)==1)
m.port_out(0xC100,0x55,1); check('AC97 stub reg', m.port_in(0xC100,1)==0x55)
try:
    m.port_out(0x604,0x2000,2); check('ACPI power off', False)
except Stop as e:
    check('ACPI power off', 'power' in e.reason, e.reason)

# 7 e1000 + virtual LAN DHCP packet path (unit, no guest CPU)
from e1000 import E1000
m = Machine(); nic = m.nic
# fake guest rings in RAM
rx_base, tx_base = 0x200000, 0x201000
for i in range(32):
    m.wr(rx_base+i*16, 0x210000+i*2048, 8)
for i in range(8):
    m.wr(tx_base+i*16, 0x220000+i*2048, 8); m.wr(tx_base+i*16+12,1,1)
nic.write(0x2800,rx_base,4); nic.write(0x2808,32*16,4); nic.write(0x2818,31,4)
nic.write(0x3800,tx_base,4); nic.write(0x3808,8*16,4)
# build DHCP discover frame in tx buf 0
import struct
bootp=bytearray(300); bootp[0]=1;bootp[1]=1;bootp[2]=6
bootp[28:34]=bytes([0x52,0x54,0,0x12,0x34,0x56])
bootp[236:240]=bytes([99,130,83,99]); bootp[240:244]=bytes([53,1,1,255])
udp=struct.pack('>HHHH',68,67,8+len(bootp),0)+bytes(bootp)
ip=struct.pack('>BBHHHBBH',0x45,0,20+len(udp),1,0x4000,64,17,0)+bytes(4)+bytes([255]*4)
frame=bytes([255]*6)+bytes([0x52,0x54,0,0x12,0x34,0x56])+struct.pack('>H',0x0800)+ip+udp
m.phys_write(0x220000,frame); m.wr(tx_base+8,len(frame),2)
nic.write(0x3818,1,4)
check('e1000 TX->LAN DHCP offer', 'dhcp-offer' in nic.log, str(nic.log))
desc=m.phys_read(rx_base,16)
check('e1000 RX descriptor DD', desc[12]&1==1, desc.hex())
buf=m.phys_read(0x210000,60)
check('DHCP offer frame eth/ip', buf[12:14]==b'\x08\x00' and buf[14]==0x45)

print(f"\n{len(PASS)} passed, {len(FAIL)} failed: {FAIL}")
sys.exit(1 if FAIL else 0)
