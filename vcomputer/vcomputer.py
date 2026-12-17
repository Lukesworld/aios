#!/usr/bin/env python3
"""AIOS VComputer v1 — our own virtual computer, from scratch, stdlib only.

An x86 emulator subset (16/32/64-bit) with virtual devices, built to host
AIOS. Not QEMU, no dependencies. Honest scope: see README-VCOMPUTER.md.
Devices: COM1 serial, ATA disk (PIO LBA28), PIT timer, PIC, PS/2 kbd/mouse
queues, VESA framebuffer (BIOS int 10h stub), PCI config stub, loopback NIC.
"""
import sys, os, struct, time
from collections import deque
try:
    from e1000 import E1000, BAR as E1000_BAR
except ImportError:
    E1000=None; E1000_BAR=0xFEBC0000
try:
    from devices import DEVICE_MAP, PCI_DEVICES, COM_PORTS
except ImportError:
    DEVICE_MAP=[]; PCI_DEVICES={}; COM_PORTS={0x3F8:0}

RAX,RCX,RDX,RBX,RSP,RBP,RSI,RDI = range(8)
CF,PF,AF,ZF,SF,TF,IF,DF,OF = 1,4,16,64,128,256,512,1024,2048
PARITY=[bin(i).count('1')%2==0 for i in range(256)]
FB_ADDR = 0xFD000000
FB_W, FB_H, FB_BPP = 1280, 1024, 32
FB_PITCH = FB_W*4
MODES = {0x11b:(1280,1024), 0x118:(1024,768), 0x115:(800,600), 0x13:(320,200)}

class Stop(Exception):
    def __init__(self, reason): self.reason = reason

class Machine:
    def __init__(self, ram_mb=64, disk=None, serial_in=b"", trace=False, vesa_max=(1280,1024)):
        self.ram = bytearray(ram_mb*1024*1024); self.ram_len=len(self.ram)
        self.fb = bytearray(FB_PITCH*FB_H)
        self.reg = [0]*16
        self.xmm = [bytearray(16) for _ in range(16)]
        self.rip = 0x7c00
        self.rflags = 2
        self.mode = 16            # 16, 32, 64
        self.seg = {'cs':0,'ds':0,'es':0,'ss':0,'fs':0,'gs':0}
        self.segbase = {k:0 for k in self.seg}
        self.cr = [0]*9; self.cr[0] = 0x10
        self.msr = {0xC0000080:0}
        self.gdtr = (0,0); self.idtr = (0,0)
        self.disk = bytearray(disk) if disk else bytearray(1024*512)
        self.serial_out = bytearray()
        self.serial_in = deque(serial_in)
        self.kbd = deque()        # scancodes
        self.mouse = deque()
        self.ps2_cmd = None; self.ps2_cfg = 0x47; self.mouse_data = deque()
        self.ticks = 0; self.insns = 0
        self.pit_reload = 0; self.pit_count = 0
        self.pic_mask = [0xFF,0xFF]; self.irq_pending = deque()
        self.ata = {'sec':0,'lba':0,'cmd':0,'buf':bytearray(),'pos':0,'status':0x40,'err':0}
        self.pci_addr = 0
        self.nic_tx = bytearray(); self.nic_rx = deque()
        self.trace = trace; self.trace_log = []
        self.halted = False; self.stop_reason = None
        self.vesa_mode = None; self.vesa_max = vesa_max
        self.rtc_reg = 0
        self.port92 = 0
        self.start = time.time()
        self.nic = E1000(self) if E1000 else None
        self.com_out=[bytearray() for _ in range(4)]; self.com_in=[deque() for _ in range(4)]
        self.com_out[0]=self.serial_out
        self.lpt_out=bytearray(); self.usb_regs={}; self.audio_regs={}
        self.apic_regs={0x20:0,0x30:0x00050014}; self.ioapic_regs={0:0,1:0x00170020}
        self.power_off=False; self.device_log=[]

    # ---------- memory ----------
    def phys_read(self, addr, n):
        addr &= (1<<64)-1
        if self.nic and E1000_BAR <= addr < E1000_BAR+0x20000:
            return self.nic.read(addr-E1000_BAR, n).to_bytes(n,'little')
        if 0xFEE00000 <= addr < 0xFEE01000:
            return (self.apic_regs.get(addr-0xFEE00000,0)).to_bytes(4,'little')[:n].ljust(n,b'\0')
        if 0xFEC00000 <= addr < 0xFEC01000:
            return (self.ioapic_regs.get((addr-0xFEC00000)//16,0)).to_bytes(4,'little')[:n].ljust(n,b'\0')
        if FB_ADDR <= addr < FB_ADDR+len(self.fb):
            o = addr-FB_ADDR; return bytes(self.fb[o:o+n]).ljust(n,b'\0')
        if addr+n <= len(self.ram): return bytes(self.ram[addr:addr+n])
        out = bytearray()
        for i in range(n):
            a = addr+i
            if FB_ADDR <= a < FB_ADDR+len(self.fb): out.append(self.fb[a-FB_ADDR])
            elif a < len(self.ram): out.append(self.ram[a])
            else: out.append(0)
        return bytes(out)
    def phys_write(self, addr, data):
        addr &= (1<<64)-1
        if self.nic and E1000_BAR <= addr < E1000_BAR+0x20000:
            self.nic.write(addr-E1000_BAR, int.from_bytes(data,'little'), len(data)); return
        if 0xFEE00000 <= addr < 0xFEE01000:
            self.apic_regs[addr-0xFEE00000]=int.from_bytes(data,'little'); return
        if 0xFEC00000 <= addr < 0xFEC01000:
            self.ioapic_regs[(addr-0xFEC00000)//16]=int.from_bytes(data,'little'); return
        if FB_ADDR <= addr and addr+len(data) <= FB_ADDR+len(self.fb):
            o = addr-FB_ADDR; self.fb[o:o+len(data)] = data; return
        if addr+len(data) <= len(self.ram):
            self.ram[addr:addr+len(data)] = data; return
        for i,b in enumerate(data):
            a = addr+i
            if FB_ADDR <= a < FB_ADDR+len(self.fb): self.fb[a-FB_ADDR] = b
            elif a < len(self.ram): self.ram[a] = b
    def rd(self, addr, n):
        if addr+n <= self.ram_len:
            return self.ram[addr] if n==1 else int.from_bytes(self.ram[addr:addr+n],'little')
        return int.from_bytes(self.phys_read(addr,n),'little')
    def wr(self, addr, val, n):
        if addr+n <= self.ram_len:
            self.ram[addr:addr+n] = (val & ((1<<(8*n))-1)).to_bytes(n,'little'); return
        self.phys_write(addr, (val & ((1<<(8*n))-1)).to_bytes(n,'little'))
    def load(self, addr, data): self.phys_write(addr, data)

    # ---------- registers ----------
    def get_reg(self, i, size, rex=False):
        if size == 1:
            if i >= 4 and not rex and self.mode != 64 or (i>=4 and i<8 and not rex):
                return (self.reg[i-4] >> 8) & 0xFF
            return self.reg[i] & 0xFF
        return self.reg[i] & ((1<<(8*size))-1)
    def set_reg(self, i, size, val, rex=False):
        if size == 1:
            if i >= 4 and i < 8 and not rex:
                self.reg[i-4] = (self.reg[i-4] & ~0xFF00) | ((val&0xFF)<<8)
            else:
                self.reg[i] = (self.reg[i] & ~0xFF) | (val&0xFF)
        elif size == 2:
            self.reg[i] = (self.reg[i] & ~0xFFFF) | (val&0xFFFF)
        elif size == 4:
            self.reg[i] = val & 0xFFFFFFFF
        else:
            self.reg[i] = val & ((1<<64)-1)
    def push(self, val, size=None):
        size = size or (8 if self.mode==64 else 4 if self.mode==32 else 2)
        self.reg[RSP] = (self.reg[RSP]-size) & ((1<<64)-1 if self.mode==64 else 0xFFFFFFFF if self.mode==32 else 0xFFFF)
        self.wr(self.segbase['ss']+self.reg[RSP], val, size)
    def pop(self, size=None):
        size = size or (8 if self.mode==64 else 4 if self.mode==32 else 2)
        v = self.rd(self.segbase['ss']+self.reg[RSP], size)
        self.reg[RSP] = (self.reg[RSP]+size) & ((1<<64)-1 if self.mode==64 else 0xFFFFFFFF if self.mode==32 else 0xFFFF)
        return v

    # ---------- flags ----------
    def set_szp(self, res, size):
        mask = (1<<(8*size))-1; res &= mask
        self.rflags &= ~(SF|ZF|PF)
        if res == 0: self.rflags |= ZF
        if res >> (8*size-1): self.rflags |= SF
        if PARITY[res & 0xFF]: self.rflags |= PF
        return res
    def alu(self, op, a, b, size):
        """op: 0 add 1 or 2 adc 3 sbb 4 and 5 sub 6 xor 7 cmp. Returns result."""
        bits = 8*size; mask = (1<<bits)-1; sign = 1<<(bits-1)
        a &= mask; b &= mask; cf = 1 if self.rflags & CF else 0
        if op == 0 or op == 2:
            r = a+b+(cf if op==2 else 0)
            self.rflags &= ~(CF|OF|AF)
            if r > mask: self.rflags |= CF
            if (a ^ r) & (b ^ r) & sign: self.rflags |= OF
            if (a ^ b ^ r) & 16: self.rflags |= AF
        elif op == 5 or op == 7 or op == 3:
            r = a-b-(cf if op==3 else 0)
            self.rflags &= ~(CF|OF|AF)
            if r < 0: self.rflags |= CF
            if (a ^ b) & (a ^ r) & sign: self.rflags |= OF
            if (a ^ b ^ r) & 16: self.rflags |= AF
        elif op == 1: r = a|b; self.rflags &= ~(CF|OF|AF)
        elif op == 4: r = a&b; self.rflags &= ~(CF|OF|AF)
        else: r = a^b; self.rflags &= ~(CF|OF|AF)
        return self.set_szp(r & mask, size)
    def cond(self, c):
        f = self.rflags
        if c==0: return bool(f&OF)
        if c==1: return not f&OF
        if c==2: return bool(f&CF)
        if c==3: return not f&CF
        if c==4: return bool(f&ZF)
        if c==5: return not f&ZF
        if c==6: return bool(f&(CF|ZF))
        if c==7: return not f&(CF|ZF)
        if c==8: return bool(f&SF)
        if c==9: return not f&SF
        if c==10: return bool(f&PF)
        if c==11: return not f&PF
        sf=bool(f&SF); of=bool(f&OF)
        if c==12: return sf!=of
        if c==13: return sf==of
        if c==14: return bool(f&ZF) or sf!=of
        return not f&ZF and sf==of

    # ---------- devices: port IO ----------
    def port_in(self, port, size):
        for base,idx in COM_PORTS.items():
            if base <= port <= base+7 and idx:
                o=port-base
                if o==0: return self.com_in[idx].popleft() if self.com_in[idx] else 0
                if o==5: return 0x20|(1 if self.com_in[idx] else 0)
                if o==6: return 0xB0
                return 0
        if port==0x379: return 0x90  # LPT status: not busy, ack
        if 0xC000 <= port <= 0xC01F: return self.usb_regs.get(port,0)
        if 0xC100 <= port <= 0xC13F: return self.audio_regs.get(port,0)
        if 0x170 <= port <= 0x177:  # ATAPI CD stub
            return 0x40 if port in (0x177,) else 0x14 if port==0x174 else 0xEB if port==0x175 else 0
        if 0x3F8 <= port <= 0x3FF:
            o = port-0x3F8
            if o == 0: return self.serial_in.popleft() if self.serial_in else 0
            if o == 5: return 0x20 | (1 if self.serial_in else 0)
            if o == 6: return 0xB0
            return 0
        if port == 0x92: return self.port92
        if port == 0x60:
            if self.mouse_data: return self.mouse_data.popleft()
            return self.kbd.popleft() if self.kbd else 0
        if port == 0x64: return (1 if (self.kbd or self.mouse_data) else 0)
        if port in (0x20,0xA0): return 0
        if port in (0x21,0xA1): return self.pic_mask[0 if port==0x21 else 1]
        if port == 0x40: return (self.ticks & 0xFF)
        if port == 0x71:
            import datetime; now = datetime.datetime.now()
            vals = {0:now.second,2:now.minute,4:now.hour,7:now.day,8:now.month,9:now.year%100}
            v = vals.get(self.rtc_reg,0); return ((v//10)<<4)|(v%10)
        if 0x1F0 <= port <= 0x1F7 or port == 0x3F6:
            return self.ata_in(port, size)
        if port == 0xCF8: return self.pci_addr
        if 0xCFC <= port <= 0xCFF:
            return self.pci_in(port-0xCFC, size)
        if port == 0x300: return len(self.nic_rx) & 0xFF
        if port == 0x301: return self.nic_rx.popleft() if self.nic_rx else 0
        return (1<<(8*size))-1
    def port_out(self, port, val, size):
        for base,idx in COM_PORTS.items():
            if base <= port <= base+7 and idx:
                if port==base: self.com_out[idx].append(val&0xFF)
                return
        if port==0x378: self.lpt_out.append(val&0xFF); return
        if 0xC000 <= port <= 0xC01F: self.usb_regs[port]=val&0xFF; return
        if 0xC100 <= port <= 0xC13F: self.audio_regs[port]=val&0xFF; return
        if port in (0x604,0xB004) and (val&0x2000 or val==0x3400):
            self.power_off=True; raise Stop('ACPI power off')
        if 0x3F8 <= port <= 0x3FF:
            if port == 0x3F8:
                for i in range(size): self.serial_out.append((val>>(8*i))&0xFF)
            return
        if port == 0x92: self.port92 = val & 0xFF; return
        if port == 0x64:
            self.ps2_cmd = val & 0xFF
            if val == 0x20: self.mouse_data.append(self.ps2_cfg)
            return
        if port == 0x60:
            if self.ps2_cmd == 0x60: self.ps2_cfg = val & 0xFF
            elif self.ps2_cmd == 0xD4: self.mouse_data.append(0xFA)
            else: self.mouse_data.append(0xFA)
            self.ps2_cmd = None; return
        if port in (0x21,0xA1): self.pic_mask[0 if port==0x21 else 1] = val & 0xFF; return
        if port == 0x70: self.rtc_reg = val & 0x7F; return
        if 0x1F0 <= port <= 0x1F7 or port == 0x3F6:
            self.ata_out(port, val); return
        if port == 0xCF8: self.pci_addr = val & 0xFFFFFFFF; return
        if port == 0x301:
            self.nic_tx.append(val & 0xFF); self.nic_rx.append(val & 0xFF); return  # loopback
        # PIT/PIC/VGA/etc: accept silently
    # ATA PIO LBA28
    def ata_in(self, port, size):
        a = self.ata
        if port == 0x1F0:
            if size == 1:
                v = a['buf'][a['pos']] if a['pos'] < len(a['buf']) else 0; a['pos'] += 1
            elif size == 2:
                v = int.from_bytes(bytes(a['buf'][a['pos']:a['pos']+2]).ljust(2,b'\0'),'little'); a['pos'] += 2
            else:
                v = int.from_bytes(bytes(a['buf'][a['pos']:a['pos']+4]).ljust(4,b'\0'),'little'); a['pos'] += 4
            if a['pos'] >= len(a['buf']) and a['buf']: a['status'] = 0x40
            return v
        if port in (0x1F7,0x3F6): return a['status']
        if port == 0x1F1: return a['err']
        if port == 0x1F2: return a['sec']
        if port == 0x1F3: return a['lba'] & 0xFF
        if port == 0x1F4: return (a['lba']>>8) & 0xFF
        if port == 0x1F5: return (a['lba']>>16) & 0xFF
        if port == 0x1F6: return 0xE0 | ((a['lba']>>24)&0xF)
        return 0
    def ata_out(self, port, val):
        a = self.ata; val &= 0xFF
        if port == 0x1F0:
            if a['pos'] < len(a['buf']): a['buf'][a['pos']] = val
            a['pos'] += 1
            if a['pos'] >= len(a['buf']) and a['cmd'] == 0x30:
                o = a['lba']*512
                if o+len(a['buf']) > len(self.disk):
                    self.disk.extend(b'\0'*(o+len(a['buf'])-len(self.disk)))
                self.disk[o:o+len(a['buf'])] = a['buf']; a['status'] = 0x40
            return
        if port == 0x1F2: a['sec'] = val
        elif port == 0x1F3: a['lba'] = (a['lba'] & ~0xFF) | val
        elif port == 0x1F4: a['lba'] = (a['lba'] & ~0xFF00) | (val<<8)
        elif port == 0x1F5: a['lba'] = (a['lba'] & ~0xFF0000) | (val<<16)
        elif port == 0x1F6: a['lba'] = (a['lba'] & 0xFFFFFF) | ((val&0xF)<<24)
        elif port == 0x1F7:
            a['cmd'] = val; n = a['sec'] or 256
            if val == 0xEC:  # IDENTIFY
                buf = bytearray(512)
                struct.pack_into('<H', buf, 0, 0x0040)
                struct.pack_into('<I', buf, 120, len(self.disk)//512)  # words 60-61
                struct.pack_into('<H', buf, 106, 0x4000)
                a['buf'] = buf; a['pos'] = 0; a['status'] = 0x48
            elif val in (0x20,0x21):  # READ
                o = a['lba']*512
                a['buf'] = bytearray(self.disk[o:o+n*512]).ljust(n*512,b'\0')
                a['pos'] = 0; a['status'] = 0x48
            elif val in (0x30,0x31):  # WRITE
                a['buf'] = bytearray(n*512); a['pos'] = 0; a['status'] = 0x48
            elif val in (0xE7,0xEA): a['status'] = 0x40  # flush
            else: a['status'] = 0x41; a['err'] = 0x04
    def pci_in(self, off, size):
        # stub: no devices except host bridge 00:00.0 vendor 0x8086
        bus = (self.pci_addr>>16)&0xFF; dev = (self.pci_addr>>11)&0x1F
        fn = (self.pci_addr>>8)&7; reg = (self.pci_addr & 0xFC) + off
        if bus or fn or dev not in PCI_DEVICES: return (1<<(8*size))-1
        vendor,device,cls,bar = PCI_DEVICES[dev]
        cfg = bytearray(64); struct.pack_into('<HH', cfg, 0, vendor, device)
        struct.pack_into('<I', cfg, 0x10, bar)
        cfg[0x0B]=(cls>>8)&0xFF; cfg[0x0A]=cls&0xFF
        return int.from_bytes(bytes(cfg[reg:reg+size]).ljust(size,b'\xff'),'little')

    # ---------- BIOS ----------
    def bios_int(self, num):
        if num == 0x10:
            ax = self.reg[RAX] & 0xFFFF
            if ax == 0x4F01:  # VESA mode info, ES:DI, CX=mode
                mode = self.reg[RCX] & 0x1FF
                if mode not in MODES:
                    self.set_reg(RAX,2,0x014F); return
                w,h = MODES[mode]
                if w>self.vesa_max[0] or h>self.vesa_max[1]:
                    self.set_reg(RAX,2,0x014F); return
                addr = self.segbase['es'] + (self.reg[RDI] & 0xFFFF)
                info = bytearray(256)
                struct.pack_into('<H', info, 0, 0x00BB)       # attrs incl LFB
                struct.pack_into('<H', info, 0x10, w*4)       # pitch
                struct.pack_into('<H', info, 0x12, w)
                struct.pack_into('<H', info, 0x14, h)
                info[0x19] = 32                               # bpp
                struct.pack_into('<I', info, 0x28, FB_ADDR)   # phys base
                self.phys_write(addr, bytes(info))
                self.set_reg(RAX,2,0x004F); return
            if ax == 0x4F02:
                mode = self.reg[RBX] & 0x1FF
                if mode in MODES:
                    self.vesa_mode = mode; self.set_reg(RAX,2,0x004F)
                else: self.set_reg(RAX,2,0x014F)
                return
            if ax == 0x4F00:
                addr = self.segbase['es'] + (self.reg[RDI] & 0xFFFF)
                self.phys_write(addr, b'VESA' + bytes(252))
                self.set_reg(RAX,2,0x004F); return
            if (ax>>8) == 0x0E:  # teletype
                self.serial_out.append(ax & 0xFF); return
            return
        if num == 0x13:  # disk: report success stub
            self.rflags &= ~CF; self.set_reg(RAX,1,0,rex=True); return
        if num == 0x16:
            self.set_reg(RAX,2,0x1C0D if not self.kbd else self.kbd.popleft()); return
        if num == 0x1A:
            self.set_reg(RCX,2,(self.ticks>>16)&0xFFFF); self.set_reg(RDX,2,self.ticks&0xFFFF); return
        # unknown BIOS int: ignore

    # ---------- CPU core ----------
    def fetch(self, n):
        a = self.segbase['cs']+self.rip
        if a+n <= self.ram_len:
            ram = self.ram
            v = ram[a] if n==1 else int.from_bytes(ram[a:a+n],'little')
        else:
            v = self.rd(a, n)
        self.rip += n
        if self.mode != 64:
            self.rip &= 0xFFFFFFFF if self.mode==32 else 0xFFFF
        return v
    def fetch_s(self, n):
        v = self.fetch(n)
        return v-(1<<(8*n)) if v >> (8*n-1) else v

    def decode_rm(self, addr_size, rex, imm_len=0):
        """Returns (reg_field, kind, value) kind='r' reg idx or 'm' linear addr."""
        self._rip_rel = False
        modrm = self.fetch(1)
        mod, reg, rm = modrm>>6, (modrm>>3)&7, modrm&7
        if rex & 4: reg += 8
        if mod == 3:
            return reg, 'r', rm + (8 if rex & 1 else 0)
        if addr_size == 2:
            combos = [(RBX,RSI),(RBX,RDI),(RBP,RSI),(RBP,RDI),(RSI,None),(RDI,None),(RBP,None),(RBX,None)]
            a,b = combos[rm]
            if mod == 0 and rm == 6:
                addr = self.fetch(2)
            else:
                addr = (self.reg[a] & 0xFFFF) + ((self.reg[b]&0xFFFF) if b is not None else 0)
                if mod == 1: addr += self.fetch_s(1)
                elif mod == 2: addr += self.fetch_s(2)
            seg = 'ss' if a == RBP and not (mod==0 and rm==6) else 'ds'
            return reg, 'm', (self.segbase[seg] + (addr & 0xFFFF)) & 0xFFFFF
        # 32/64 addressing
        base = None; index = None; scale = 1; disp = 0
        if rm == 4:  # SIB
            sib = self.fetch(1)
            scale = 1 << (sib>>6); idx = (sib>>3)&7; bas = sib&7
            if rex & 2: idx += 8
            if rex & 1: bas += 8
            if idx != 4 or (rex & 2): index = idx
            if mod == 0 and (bas & 7) == 5:
                disp = self.fetch_s(4)
            else: base = bas
        elif mod == 0 and rm == 5:
            disp = self.fetch_s(4)
            if self.mode == 64:
                self._rip_rel = True
                return reg, 'm', (self.rip + imm_len + disp) & ((1<<64)-1)
            return reg, 'm', disp & 0xFFFFFFFF
        else:
            base = rm + (8 if rex & 1 else 0)
        if mod == 1: disp += self.fetch_s(1)
        elif mod == 2: disp += self.fetch_s(4)
        addr = disp
        if base is not None: addr += self.reg[base]
        if index is not None: addr += self.reg[index]*scale
        if addr_size == 4: addr &= 0xFFFFFFFF
        seg = 'ss' if base in (RBP,RSP) else 'ds'
        return reg, 'm', (self.segbase[seg]+addr) & ((1<<64)-1)
    def rm_read(self, kind, val, size, rex):
        return self.get_reg(val,size,rex) if kind=='r' else self.rd(val,size)
    def rm_write(self, kind, val, size, data, rex):
        if kind=='r': self.set_reg(val,size,data,rex)
        else: self.wr(val,data,size)

    def deliver_irq(self, irq):
        vec = irq + (0x20 if irq < 8 else 0x28)
        base, limit = self.idtr
        if not base: return False
        ent = self.phys_read(base+vec*16, 16)
        off = struct.unpack_from('<H',ent,0)[0] | (struct.unpack_from('<H',ent,6)[0]<<16) | (struct.unpack_from('<I',ent,8)[0]<<32)
        sel = struct.unpack_from('<H',ent,2)[0]
        if not sel: return False
        self.push(self.rflags,8); self.push(self.seg['cs'],8); self.push(self.rip,8)
        self.rflags &= ~IF
        self.rip = off
        return True

    def run(self, max_insns=20_000_000, time_limit=30, stop_on_serial=None):
        t0 = time.time()
        try:
            while self.insns < max_insns:
                if (self.insns & 0x3FFFF) == 0 and self.insns:
                    if time.time()-t0 > time_limit: raise Stop('time limit')
                    if stop_on_serial and stop_on_serial in bytes(self.serial_out):
                        raise Stop('serial marker')
                # timer: 1 tick per 200k insns, IRQ0 if unmasked
                if self.insns and self.insns % 20000 == 0:
                    self.ticks += 1
                    if self.mode==64 and (self.rflags & IF) and not (self.pic_mask[0]&1):
                        self.deliver_irq(0)
                    elif self.kbd and self.mode==64 and (self.rflags & IF) and not (self.pic_mask[0]&2):
                        self.deliver_irq(1)
                self.step(); self.insns += 1
            raise Stop('instruction limit')
        except Stop as e:
            self.stop_reason = e.reason
        return self.stop_reason

    def step(self):
        pc0 = self.rip
        if self.trace and len(self.trace_log) < 5000:
            self.trace_log.append(f"{self.mode}b {self.segbase['cs']+pc0:#x} "
                + self.phys_read(self.segbase['cs']+pc0,8).hex())
        rex = 0; op66 = op67 = rep = repne = False; seg_ovr = None
        ram = self.ram; csbase = self.segbase['cs']
        while True:
            a = csbase+self.rip
            if a < self.ram_len:
                b = ram[a]; self.rip += 1
                if self.mode != 64: self.rip &= 0xFFFFFFFF if self.mode==32 else 0xFFFF
            else:
                b = self.fetch(1)
            if b == 0x66: op66 = True
            elif b == 0x67: op67 = True
            elif b == 0xF3: rep = True
            elif b == 0xF2: repne = True
            elif b == 0xF0: pass
            elif b in (0x2E,0x36,0x3E,0x26,0x64,0x65): seg_ovr = b
            elif self.mode==64 and 0x40 <= b <= 0x4F: rex = (b & 0xF) | 0x10  # 0x10 = REX present
            else: break
        op = b
        dsize = 2 if self.mode==16 else 4
        if op66: dsize = 4 if dsize==2 else 2
        if rex & 8: dsize = 8
        asize = 2 if self.mode==16 else 8 if self.mode==64 else 4
        if op67: asize = {2:4,4:2,8:4}[asize]
        R = bool(rex)
        def rm(imm_len=0):
            return self.decode_rm(asize, rex, imm_len)
        # ---- two-byte ----
        if op == 0x0F:
            op2 = self.fetch(1)
            if op2 == 0x05: raise Stop('syscall (unsupported)')
            if op2 == 0x0B: raise Stop(f'UD2 at {pc0:#x}')
            if op2 in (0x1F,0x1E):  # NOP rm / ENDBR64
                r,k,v = rm(); return
            if op2 in (0x20,0x22):
                r,k,v = rm(); crn = r & 7
                if op2 == 0x20: self.set_reg(v if k=='r' else 0, 8, self.cr[crn], R)
                else: self.cr[crn] = self.get_reg(v,8,R) if k=='r' else self.rd(v,8)
                return
            if op2 in (0x21,0x23): r,k,v = rm(); return  # debug regs stub
            if op2 == 0x30: self.msr[self.reg[RCX]&0xFFFFFFFF] = (self.reg[RDX]<<32)|(self.reg[RAX]&0xFFFFFFFF); return
            if op2 == 0x32:
                v = self.msr.get(self.reg[RCX]&0xFFFFFFFF,0)
                self.set_reg(RAX,4,v); self.set_reg(RDX,4,v>>32); return
            if op2 == 0x31:
                t = self.insns*10; self.set_reg(RAX,4,t); self.set_reg(RDX,4,t>>32); return
            if op2 == 0xA2:  # CPUID: claim long mode capable
                leaf = self.reg[RAX]&0xFFFFFFFF
                if leaf == 0x80000001: self.set_reg(RDX,4,1<<29); self.set_reg(RCX,4,0)
                elif leaf == 0x80000000: self.set_reg(RAX,4,0x80000001)
                else:
                    self.set_reg(RAX,4,1); self.set_reg(RBX,4,0x756e6547)
                    self.set_reg(RCX,4,0x6c65746e); self.set_reg(RDX,4,0x49656e69)
                return
            if 0x40 <= op2 <= 0x4F:  # CMOVcc
                r,k,v = rm()
                if self.cond(op2&0xF): self.set_reg(r,dsize,self.rm_read(k,v,dsize,R),R)
                return
            if 0x80 <= op2 <= 0x8F:
                rel = self.fetch_s(4 if self.mode!=16 or op66 else 2)
                if self.cond(op2&0xF): self.rip = (self.rip+rel) & ((1<<64)-1 if self.mode==64 else 0xFFFFFFFF)
                return
            if 0x90 <= op2 <= 0x9F:
                r,k,v = rm(); self.rm_write(k,v,1,1 if self.cond(op2&0xF) else 0,R); return
            if op2 in (0xB6,0xB7,0xBE,0xBF):
                src = 1 if op2 in (0xB6,0xBE) else 2
                r,k,v = rm(); val = self.rm_read(k,v,src,R)
                if op2 in (0xBE,0xBF) and val >> (8*src-1): val -= 1<<(8*src)
                self.set_reg(r, dsize if dsize>2 else 4 if self.mode!=16 else 2, val, R); return
            if op2 == 0xAF:
                r,k,v = rm()
                a = self.get_reg(r,dsize,R); b2 = self.rm_read(k,v,dsize,R)
                sa = a-(1<<(8*dsize)) if a>>(8*dsize-1) else a
                sb = b2-(1<<(8*dsize)) if b2>>(8*dsize-1) else b2
                res = sa*sb; self.set_reg(r,dsize,res,R); self.set_szp(res,dsize)
                self.rflags &= ~(CF|OF)
                if res != (res & ((1<<(8*dsize))-1)) and not (-(1<<(8*dsize-1)) <= res < (1<<(8*dsize-1))):
                    self.rflags |= CF|OF
                return
            if op2 in (0xA3,0xAB,0xB3,0xBB,0xBA):  # BT/BTS/BTR/BTC
                if op2 == 0xBA:
                    r,k,v = rm(1); imm = self.fetch(1); sub = r & 7
                    val = self.rm_read(k,v,dsize,R); bit = imm % (8*dsize)
                    if (val>>bit)&1: self.rflags |= CF
                    else: self.rflags &= ~CF
                    if sub == 5: val |= 1<<bit
                    elif sub == 6: val &= ~(1<<bit)
                    elif sub == 7: val ^= 1<<bit
                    if sub >= 5: self.rm_write(k,v,dsize,val,R)
                    return
                r,k,v = rm(); val = self.rm_read(k,v,dsize,R)
                bit = self.get_reg(r,dsize,R) % (8*dsize)
                if (val>>bit)&1: self.rflags |= CF
                else: self.rflags &= ~CF
                if op2==0xAB: val |= 1<<bit
                elif op2==0xB3: val &= ~(1<<bit)
                elif op2==0xBB: val ^= 1<<bit
                if op2 != 0xA3: self.rm_write(k,v,dsize,val,R)
                return
            if op2 in (0xA4,0xA5,0xAC,0xAD):  # SHLD/SHRD
                r,k,v = rm()
                cnt = (self.fetch(1) if op2 in (0xA4,0xAC) else self.get_reg(RCX,1,R)) & 63
                val = self.rm_read(k,v,dsize,R); src = self.get_reg(r,dsize,R)
                bits = 8*dsize; mask = (1<<bits)-1
                if cnt:
                    if op2 in (0xA4,0xA5):
                        res = ((val<<cnt) | (src>>(bits-cnt) if cnt<bits else 0)) & mask
                    else:
                        res = ((val>>cnt) | (src<<(bits-cnt) if cnt<bits else 0)) & mask
                    self.rm_write(k,v,dsize,res,R); self.set_szp(res,dsize)
                return
            if op2 in (0xB0,0xB1):  # CMPXCHG
                sz = 1 if op2==0xB0 else dsize
                r,k,v = rm(); cur = self.rm_read(k,v,sz,R)
                acc = self.get_reg(RAX,sz,R)
                self.alu(7,acc,cur,sz)
                if acc == cur: self.rm_write(k,v,sz,self.get_reg(r,sz,R),R)
                else: self.set_reg(RAX,sz,cur,R)
                return
            if op2 in (0xC0,0xC1):  # XADD
                sz = 1 if op2==0xC0 else dsize
                r,k,v = rm(); cur = self.rm_read(k,v,sz,R)
                res = self.alu(0,cur,self.get_reg(r,sz,R),sz)
                self.rm_write(k,v,sz,res,R); self.set_reg(r,sz,cur,R); return
            if 0xC8 <= op2 <= 0xCF:  # BSWAP
                i = (op2&7)+(8 if rex&1 else 0)
                v = self.get_reg(i,4,R); self.set_reg(i,4,int.from_bytes(v.to_bytes(4,'little'),'big'),R); return
            if op2 in (0x10,0x11,0x28,0x29,0x6F,0x7F,0xEF,0x57,0x2A,0x2C,0x2D,0x58,0x59,0x5C,0x5E,0x5F,0xC6,0xFE,0x6E,0x7E,0xD6,0x12,0x13,0x16,0x17,0x51,0x54,0x55,0x56,0x5A,0x2E,0x2F,0x14,0x15,0xDB,0xDF,0xE7,0xF7,0x6C,0x6D,0x60,0x61,0x62,0x63,0x64,0x65,0x66,0x67,0x68,0x69,0x6A,0x6B,0x70,0x71,0x72,0x73,0x74,0x75,0x76,0xD1,0xD2,0xD3,0xD4,0xD5,0xD7,0xD8,0xD9,0xDA,0xDC,0xDD,0xDE,0xE0,0xE1,0xE2,0xE3,0xE4,0xE5,0xE8,0xE9,0xEA,0xEB,0xEC,0xED,0xEE,0xF1,0xF2,0xF3,0xF4,0xF5,0xF6,0xF8,0xF9,0xFA,0xFB,0xFC,0xFD,0x50):
                return self.sse(op2, op66, rep, repne, asize, rex, pc0)
            if op2 == 0xAE:  # fxsave/mfence etc: consume rm, no-op
                r,k,v = rm(); return
            if op2 in (0x00,0x01):  # lgdt/lidt/sldt... group
                r,k,v = rm(); sub = r & 7
                if op2 == 0x01 and sub in (2,3):
                    addr = v if k=='m' else 0
                    limit = self.rd(addr,2)
                    base = self.rd(addr+2, 8 if self.mode==64 else 4)
                    if sub == 2: self.gdtr = (base,limit)
                    else: self.idtr = (base,limit)
                elif op2 == 0x01 and sub == 7:
                    pass  # invlpg/clflush-ish
                return
            raise Stop(f'unsupported opcode 0f {op2:02x} at {self.mode}b {pc0:#x} bytes={self.phys_read(pc0,8).hex()}')
        # ---- ALU pattern 00-3D ----
        if op < 0x40 and (op & 7) < 6 and op not in (0x06,0x07,0x0E,0x16,0x17,0x1E,0x27,0x2F,0x37,0x3F):
            aluop = op >> 3; form = op & 7
            if form <= 3:
                sz = 1 if form in (0,2) else dsize
                r,k,v = rm()
                if form in (0,1):
                    res = self.alu(aluop, self.rm_read(k,v,sz,R), self.get_reg(r,sz,R), sz)
                    if aluop != 7: self.rm_write(k,v,sz,res,R)
                else:
                    res = self.alu(aluop, self.get_reg(r,sz,R), self.rm_read(k,v,sz,R), sz)
                    if aluop != 7: self.set_reg(r,sz,res,R)
                return
            sz = 1 if form == 4 else dsize
            imm = self.fetch_s(min(sz,4)) & ((1<<(8*sz))-1)
            res = self.alu(aluop, self.get_reg(RAX,sz,R), imm, sz)
            if aluop != 7: self.set_reg(RAX,sz,res,R)
            return
        if self.mode != 64 and 0x40 <= op <= 0x47:
            i = op&7; v = self.get_reg(i,dsize,R)
            cf = self.rflags & CF; res = self.alu(0,v,1,dsize)
            self.rflags = (self.rflags & ~CF) | cf; self.set_reg(i,dsize,res,R); return
        if self.mode != 64 and 0x48 <= op <= 0x4F:
            i = op&7; v = self.get_reg(i,dsize,R)
            cf = self.rflags & CF; res = self.alu(5,v,1,dsize)
            self.rflags = (self.rflags & ~CF) | cf; self.set_reg(i,dsize,res,R); return
        if 0x50 <= op <= 0x57:
            self.push(self.reg[(op&7)+(8 if rex&1 else 0)]); return
        if 0x58 <= op <= 0x5F:
            v = self.pop(); self.reg[(op&7)+(8 if rex&1 else 0)] = v; return
        if op == 0x60 and self.mode != 64:
            sp = self.reg[RSP]
            for i in (RAX,RCX,RDX,RBX): self.push(self.reg[i],2 if self.mode==16 else 4)
            self.push(sp,2 if self.mode==16 else 4)
            for i in (RBP,RSI,RDI): self.push(self.reg[i],2 if self.mode==16 else 4)
            return
        if op == 0x61 and self.mode != 64:
            sz = 2 if self.mode==16 else 4
            self.reg[RDI]=self.pop(sz); self.reg[RSI]=self.pop(sz); self.reg[RBP]=self.pop(sz)
            self.pop(sz); self.reg[RBX]=self.pop(sz); self.reg[RDX]=self.pop(sz)
            self.reg[RCX]=self.pop(sz); self.reg[RAX]=self.pop(sz); return
        if op == 0x63 and self.mode == 64:  # MOVSXD
            r,k,v = rm(); val = self.rm_read(k,v,4,R)
            if val >> 31: val -= 1<<32
            self.set_reg(r,8,val,R); return
        if op == 0x68: self.push(self.fetch_s(dsize if dsize<8 else 4)); return
        if op == 0x6A: self.push(self.fetch_s(1)); return
        if op in (0x69,0x6B):
            r,k,v = rm(4 if op==0x69 and dsize>=4 else 2 if op==0x69 else 1); imm = self.fetch_s(4 if op==0x69 and dsize>=4 else 2 if op==0x69 else 1)
            a = self.rm_read(k,v,dsize,R)
            sa = a-(1<<(8*dsize)) if a>>(8*dsize-1) else a
            res = sa*imm; self.set_reg(r,dsize,res,R); self.set_szp(res,dsize); return
        if 0x70 <= op <= 0x7F:
            rel = self.fetch_s(1)
            if self.cond(op&0xF):
                self.rip = (self.rip+rel) & ((1<<64)-1 if self.mode==64 else 0xFFFFFFFF if self.mode==32 else 0xFFFF)
            return
        if op in (0x80,0x81,0x83):
            sz = 1 if op==0x80 else dsize
            r,k,v = rm(1 if op in (0x80,0x83) else (4 if dsize>=4 else 2)); sub = r & 7
            imm = self.fetch(1) if op in (0x80,0x83) else self.fetch(4 if dsize>=4 else 2)
            if op == 0x83 and imm >> 7: imm -= 256
            res = self.alu(sub, self.rm_read(k,v,sz,R), imm & ((1<<(8*sz))-1), sz)
            if sub != 7: self.rm_write(k,v,sz,res,R)
            return
        if op in (0x84,0x85):
            sz = 1 if op==0x84 else dsize
            r,k,v = rm(); self.alu(4, self.rm_read(k,v,sz,R), self.get_reg(r,sz,R), sz); return
        if op in (0x86,0x87):
            sz = 1 if op==0x86 else dsize
            r,k,v = rm(); a = self.rm_read(k,v,sz,R); b2 = self.get_reg(r,sz,R)
            self.rm_write(k,v,sz,b2,R); self.set_reg(r,sz,a,R); return
        if op in (0x88,0x89,0x8A,0x8B):
            sz = 1 if op in (0x88,0x8A) else dsize
            r,k,v = rm()
            if op in (0x88,0x89): self.rm_write(k,v,sz,self.get_reg(r,sz,R),R)
            else: self.set_reg(r,sz,self.rm_read(k,v,sz,R),R)
            return
        if op == 0x8C:
            r,k,v = rm(); names=['es','cs','ss','ds','fs','gs']
            self.rm_write(k,v,2,self.seg[names[r&7]],R); return
        if op == 0x8E:
            r,k,v = rm(); names=['es','cs','ss','ds','fs','gs']
            name = names[r&7]; sel = self.rm_read(k,v,2,R)
            self.seg[name] = sel
            self.segbase[name] = (sel<<4) if self.mode==16 else 0
            return
        if op == 0x8D:
            r,k,v = rm(); self.set_reg(r, dsize, v - self.segbase['ds'], R); return
        if op == 0x8F:
            r,k,v = rm(); self.rm_write(k,v,dsize,self.pop(),R); return
        if op == 0x90: return
        if 0x91 <= op <= 0x97:
            i = (op&7)+(8 if rex&1 else 0)
            a = self.get_reg(RAX,dsize,R); self.set_reg(RAX,dsize,self.get_reg(i,dsize,R),R)
            self.set_reg(i,dsize,a,R); return
        if op == 0x98:
            if dsize == 2: self.set_reg(RAX,2, self.get_reg(RAX,1,R) - (256 if self.get_reg(RAX,1,R)>>7 else 0), R)
            elif dsize == 4:
                v = self.get_reg(RAX,2,R); self.set_reg(RAX,4, v-(1<<16) if v>>15 else v, R)
            else:
                v = self.get_reg(RAX,4,R); self.set_reg(RAX,8, v-(1<<32) if v>>31 else v, R)
            return
        if op == 0x99:
            v = self.get_reg(RAX,dsize,R)
            self.set_reg(RDX,dsize, (1<<(8*dsize))-1 if v>>(8*dsize-1) else 0, R); return
        if op in (0x9C,0x9D):
            if op == 0x9C: self.push(self.rflags)
            else: self.rflags = (self.pop() & 0x3F7FD5) | 2
            return
        if op in (0xA0,0xA1,0xA2,0xA3):
            sz = 1 if op in (0xA0,0xA2) else dsize
            addr = self.fetch(asize)
            if op in (0xA0,0xA1): self.set_reg(RAX,sz,self.rd(self.segbase['ds']+addr,sz),R)
            else: self.wr(self.segbase['ds']+addr,self.get_reg(RAX,sz,R),sz)
            return
        if op in (0xA4,0xA5,0xAA,0xAB,0xAC,0xAD,0xAE,0xAF):
            return self.string_op(op, dsize, asize, rep, repne)
        if op in (0xA8,0xA9):
            sz = 1 if op==0xA8 else dsize
            self.alu(4,self.get_reg(RAX,sz,R),self.fetch_s(min(sz,4)) & ((1<<(8*sz))-1),sz); return
        if 0xB0 <= op <= 0xB7:
            i = (op&7)+(8 if rex&1 else 0); self.set_reg(i,1,self.fetch(1),R); return
        if 0xB8 <= op <= 0xBF:
            i = (op&7)+(8 if rex&1 else 0)
            self.set_reg(i,dsize,self.fetch(dsize),R); return
        if op in (0xC0,0xC1,0xD0,0xD1,0xD2,0xD3):
            sz = 1 if op in (0xC0,0xD0,0xD2) else dsize
            r,k,v = rm(1 if op in (0xC0,0xC1) else 0); sub = r & 7
            cnt = self.fetch(1) if op in (0xC0,0xC1) else 1 if op in (0xD0,0xD1) else self.get_reg(RCX,1,R)
            cnt &= 63 if self.mode==64 else 31
            val = self.rm_read(k,v,sz,R); bits = 8*sz; mask=(1<<bits)-1
            if cnt:
                if sub == 0:  # rol
                    cnt %= bits; res = ((val<<cnt)|(val>>(bits-cnt)))&mask if cnt else val
                    self.rflags = (self.rflags & ~CF) | (res&1)
                elif sub == 1:  # ror
                    cnt %= bits; res = ((val>>cnt)|(val<<(bits-cnt)))&mask if cnt else val
                    self.rflags = (self.rflags & ~CF) | ((res>>(bits-1))&1)
                elif sub == 4:  # shl
                    res = (val<<cnt)&mask
                    self.rflags = (self.rflags & ~CF) | (CF if cnt<=bits and (val>>(bits-cnt))&1 else 0)
                    self.set_szp(res,sz)
                elif sub == 5:  # shr
                    res = val>>cnt if cnt<bits else 0
                    self.rflags = (self.rflags & ~CF) | (CF if cnt<=bits and (val>>(cnt-1))&1 else 0)
                    self.set_szp(res,sz)
                elif sub == 7:  # sar
                    sv = val-(1<<bits) if val>>(bits-1) else val
                    res = (sv>>cnt)&mask; self.set_szp(res,sz)
                    self.rflags = (self.rflags & ~CF) | (CF if (sv>>(cnt-1))&1 else 0)
                else: raise Stop(f'unsupported shift sub {sub} at {pc0:#x}')
                self.rm_write(k,v,sz,res,R)
            return
        if op in (0xC2,0xC3):
            imm = self.fetch(2) if op==0xC2 else 0
            self.rip = self.pop()
            if imm: self.reg[RSP] = (self.reg[RSP]+imm) & ((1<<64)-1)
            return
        if op in (0xC6,0xC7):
            sz = 1 if op==0xC6 else dsize
            r,k,v = rm(sz if sz<8 else 4); imm = self.fetch(sz if sz<8 else 4)
            if sz==8 and imm>>31: imm -= 1<<32
            self.rm_write(k,v,sz,imm,R); return
        if op == 0xC8:  # enter
            self.fetch(2); self.fetch(1); self.push(self.reg[RBP]); self.reg[RBP]=self.reg[RSP]; return
        if op == 0xC9:
            self.reg[RSP] = self.reg[RBP]; self.reg[RBP] = self.pop(); return
        if op == 0xCC: raise Stop(f'INT3 at {pc0:#x}')
        if op == 0xCD:
            num = self.fetch(1)
            if self.mode == 16: self.bios_int(num)
            else: raise Stop(f'INT {num:#x} in {self.mode}b mode at {pc0:#x}')
            return
        if op == 0xCF:  # iret
            self.rip = self.pop()
            cs = self.pop(); self.seg['cs'] = cs
            self.rflags = (self.pop() & 0x3F7FD5) | 2
            return
        if op in (0xE0,0xE1,0xE2,0xE3):
            rel = self.fetch_s(1)
            if op != 0xE3:
                self.reg[RCX] = (self.reg[RCX]-1) & ((1<<64)-1 if self.mode==64 else 0xFFFFFFFF if self.mode==32 else 0xFFFF)
            take = (self.reg[RCX] & (0xFFFF if asize==2 else 0xFFFFFFFF if asize==4 else (1<<64)-1)) != 0
            if op == 0xE3: take = not take
            if op == 0xE0: take = take and not (self.rflags & ZF)
            if op == 0xE1: take = take and bool(self.rflags & ZF)
            if take: self.rip = (self.rip+rel) & ((1<<64)-1 if self.mode==64 else 0xFFFFFFFF)
            return
        if op in (0xE4,0xE5,0xE6,0xE7,0xEC,0xED,0xEE,0xEF):
            sz = 1 if op in (0xE4,0xE6,0xEC,0xEE) else dsize
            port = self.fetch(1) if op in (0xE4,0xE5,0xE6,0xE7) else self.reg[RDX]&0xFFFF
            if op in (0xE4,0xE5,0xEC,0xED): self.set_reg(RAX,sz,self.port_in(port,sz),R)
            else: self.port_out(port,self.get_reg(RAX,sz,R),sz)
            return
        if op == 0xE8:
            rel = self.fetch_s(4 if self.mode!=16 else 2)
            self.push(self.rip)
            self.rip = (self.rip+rel) & ((1<<64)-1 if self.mode==64 else 0xFFFFFFFF if self.mode==32 else 0xFFFF)
            return
        if op == 0xE9:
            rel = self.fetch_s(4 if self.mode!=16 else 2)
            self.rip = (self.rip+rel) & ((1<<64)-1 if self.mode==64 else 0xFFFFFFFF if self.mode==32 else 0xFFFF)
            return
        if op == 0xEA:  # far jump imm
            if self.mode == 16:
                off = self.fetch(2); sel = self.fetch(2)
            else:
                off = self.fetch(4); sel = self.fetch(2)
            return self.far_jump(sel, off, pc0)
        if op == 0xEB:
            rel = self.fetch_s(1)
            self.rip = (self.rip+rel) & ((1<<64)-1 if self.mode==64 else 0xFFFFFFFF if self.mode==32 else 0xFFFF)
            return
        if op == 0xF4:
            if self.rflags & IF:
                self.ticks += 1
                if self.mode==64 and not (self.pic_mask[0]&1) and self.deliver_irq(0): return
            raise Stop(f'HLT at {self.mode}b {pc0:#x}')
        if op == 0xF5: self.rflags ^= CF; return
        if op in (0xF6,0xF7):
            sz = 1 if op==0xF6 else dsize
            r,k,v = rm(); sub = r & 7
            if sub == 0 and k == 'm' and getattr(self,'_rip_rel',False): v += sz
            val = self.rm_read(k,v,sz,R)
            if sub == 0:
                self.alu(4,val,self.fetch(sz),sz); return
            if sub == 2: self.rm_write(k,v,sz,~val,R); return
            if sub == 3:
                res = self.alu(5,0,val,sz); self.rm_write(k,v,sz,res,R)
                if val: self.rflags |= CF
                return
            if sub in (4,5):  # mul/imul
                a = self.get_reg(RAX,sz,R)
                if sub == 5:
                    sa = a-(1<<(8*sz)) if a>>(8*sz-1) else a
                    sb = val-(1<<(8*sz)) if val>>(8*sz-1) else val
                    res = sa*sb
                else: res = a*val
                if sz == 1: self.set_reg(RAX,2,res,R)
                else:
                    self.set_reg(RAX,sz,res,R); self.set_reg(RDX,sz,res>>(8*sz),R)
                self.set_szp(res,sz); return
            if sub in (6,7):  # div/idiv
                if val == 0: raise Stop(f'divide by zero at {pc0:#x}')
                if sz == 1:
                    dvd = self.get_reg(RAX,2,R)
                    if sub == 7:
                        sd = dvd-(1<<16) if dvd>>15 else dvd
                        sv = val-256 if val>>7 else val
                        q = int(sd/sv); rem = sd-q*sv
                    else: q, rem = divmod(dvd,val)
                    self.set_reg(RAX,1,q,R); self.set_reg(RAX,1,rem,R)  # AH via high byte
                    self.reg[RAX] = (self.reg[RAX] & ~0xFFFF) | ((rem&0xFF)<<8) | (q&0xFF)
                else:
                    dvd = (self.get_reg(RDX,sz,R)<<(8*sz)) | self.get_reg(RAX,sz,R)
                    if sub == 7:
                        if dvd >> (16*sz-1): dvd -= 1<<(16*sz)
                        sv = val-(1<<(8*sz)) if val>>(8*sz-1) else val
                        q = int(dvd/sv); rem = dvd-q*sv
                    else: q, rem = divmod(dvd,val)
                    self.set_reg(RAX,sz,q,R); self.set_reg(RDX,sz,rem,R)
                return
            raise Stop(f'unsupported F6/F7 sub {sub} at {pc0:#x}')
        if op == 0xF8: self.rflags &= ~CF; return
        if op == 0xF9: self.rflags |= CF; return
        if op == 0xFA: self.rflags &= ~IF; return
        if op == 0xFB: self.rflags |= IF; return
        if op == 0xFC: self.rflags &= ~DF; return
        if op == 0xFD: self.rflags |= DF; return
        if op in (0xFE,0xFF):
            sz = 1 if op==0xFE else dsize
            r,k,v = rm(); sub = r & 7
            if sub in (0,1):
                cf = self.rflags & CF
                res = self.alu(0 if sub==0 else 5, self.rm_read(k,v,sz,R), 1, sz)
                self.rflags = (self.rflags & ~CF) | cf
                self.rm_write(k,v,sz,res,R); return
            if op == 0xFF and sub == 2:
                target = self.rm_read(k,v,8 if self.mode==64 else sz,R)
                self.push(self.rip); self.rip = target; return
            if op == 0xFF and sub == 4:
                self.rip = self.rm_read(k,v,8 if self.mode==64 else sz,R); return
            if op == 0xFF and sub in (3,5):  # far call/jmp mptr
                addr = v
                off = self.rd(addr, 4 if self.mode!=16 else 2)
                sel = self.rd(addr+(4 if self.mode!=16 else 2),2)
                if sub == 3:
                    self.push(self.seg['cs']); self.push(self.rip)
                return self.far_jump(sel, off, pc0)
            if op == 0xFF and sub == 6:
                self.push(self.rm_read(k,v,sz,R)); return
            raise Stop(f'unsupported FE/FF sub {sub} at {pc0:#x}')
        raise Stop(f'unsupported opcode {op:02x} at {self.mode}b {pc0:#x} bytes={self.phys_read(self.segbase["cs"]+pc0,8).hex()}')

    def far_jump(self, sel, off, pc0):
        self.seg['cs'] = sel
        if self.mode == 16 and (self.cr[0] & 1):
            # entering protected mode: descriptor decides 32-bit
            base, limit = self.gdtr
            desc = self.phys_read(base+sel, 8)
            db = (desc[6] >> 6) & 1; L = (desc[6] >> 5) & 1
            self.mode = 64 if L else 32 if db else 16
            self.segbase['cs'] = 0
        elif self.mode == 32:
            base, limit = self.gdtr
            desc = self.phys_read(base+sel, 8)
            if (desc[6] >> 5) & 1: self.mode = 64
            self.segbase['cs'] = 0
        else:
            self.segbase['cs'] = sel << 4 if self.mode==16 else 0
        self.rip = off

    def string_op(self, op, dsize, asize, rep, repne):
        sz = 1 if op in (0xA4,0xAA,0xAC,0xAE) else dsize
        step = -sz if self.rflags & DF else sz
        mask = (1<<64)-1 if asize==8 else (1<<(8*asize))-1
        count = (self.reg[RCX] & mask) if rep or repne else 1
        # fast path for rep movs/stos with DF=0
        if rep and step > 0 and op in (0xA4,0xA5) and count:
            src = self.segbase['ds']+self.reg[RSI]; dst = self.segbase['es']+self.reg[RDI]
            data = self.phys_read(src, count*sz); self.phys_write(dst, data)
            self.reg[RSI] = (self.reg[RSI]+count*sz) & mask
            self.reg[RDI] = (self.reg[RDI]+count*sz) & mask
            self.reg[RCX] = 0; return
        if rep and step > 0 and op in (0xAA,0xAB) and count:
            val = self.get_reg(RAX,sz,False).to_bytes(sz,'little')
            self.phys_write(self.segbase['es']+self.reg[RDI], val*count)
            self.reg[RDI] = (self.reg[RDI]+count*sz) & mask
            self.reg[RCX] = 0; return
        n = 0
        while n < count:
            if op in (0xA4,0xA5):
                self.wr(self.segbase['es']+self.reg[RDI],
                        self.rd(self.segbase['ds']+self.reg[RSI],sz),sz)
                self.reg[RSI] = (self.reg[RSI]+step) & mask
                self.reg[RDI] = (self.reg[RDI]+step) & mask
            elif op in (0xAA,0xAB):
                self.wr(self.segbase['es']+self.reg[RDI], self.get_reg(RAX,sz,False), sz)
                self.reg[RDI] = (self.reg[RDI]+step) & mask
            elif op in (0xAC,0xAD):
                self.set_reg(RAX,sz,self.rd(self.segbase['ds']+self.reg[RSI],sz),False)
                self.reg[RSI] = (self.reg[RSI]+step) & mask
            else:  # scas
                self.alu(7,self.get_reg(RAX,sz,False),self.rd(self.segbase['es']+self.reg[RDI],sz),sz)
                self.reg[RDI] = (self.reg[RDI]+step) & mask
            n += 1
            if rep or repne:
                self.reg[RCX] = (self.reg[RCX]-1) & mask
                if op in (0xAE,0xAF):
                    if rep and not (self.rflags & ZF): break
                    if repne and (self.rflags & ZF): break
        if rep or repne: self.reg[RCX] &= mask

    def sse(self, op2, op66, rep, repne, asize, rex, pc0):
        """Minimal SSE: moves, xor, float scalar arith (via struct)."""
        r,k,v = self.decode_rm(asize, rex)
        def rd128():
            if k=='r': return bytes(self.xmm[v])
            return self.phys_read(v,16)
        def wr128(data):
            if k=='r': self.xmm[v][:] = data[:16].ljust(16,b'\0')
            else: self.phys_write(v, data[:16])
        if op2 in (0x10,0x28,0x6F):
            if k=='m' and v+16<=self.ram_len: self.xmm[r][:] = self.ram[v:v+16]
            elif k=='r': self.xmm[r][:] = self.xmm[v]
            else: self.xmm[r][:] = rd128()
            return
        if op2 in (0x11,0x29,0x7F):
            if k=='m' and v+16<=self.ram_len: self.ram[v:v+16] = self.xmm[r]
            elif k=='r': self.xmm[v][:] = self.xmm[r]
            else: wr128(bytes(self.xmm[r]))
            return
        if op2 in (0xEF,0x57):
            a = bytes(self.xmm[r]); b = rd128()
            self.xmm[r][:] = bytes(x^y for x,y in zip(a,b)); return
        if op2 in (0x58,0x59,0x5C,0x5E,0x5F,0xFE):
            # scalar single (F3) or double (F2); packed fallback = scalar lane0
            dbl = repne
            fmt = '<d' if dbl else '<f'; sz = 8 if dbl else 4
            a = struct.unpack(fmt, bytes(self.xmm[r][:sz]))[0]
            b = struct.unpack(fmt, rd128()[:sz])[0]
            try:
                res = {0x58:a+b,0x59:a*b,0x5C:a-b,0x5E:a/b if b else float('inf'),
                       0x5F:max(a,b),0xFE:a-b}[op2]
            except Exception: res = 0.0
            self.xmm[r][:sz] = struct.pack(fmt,res); return
        if op2 == 0x2A:  # cvtsi2ss/sd
            sz = 8 if rex&8 else 4
            val = self.rm_read(k,v,sz,bool(rex))
            if val >> (8*sz-1): val -= 1<<(8*sz)
            if repne: self.xmm[r][:8] = struct.pack('<d',float(val))
            else: self.xmm[r][:4] = struct.pack('<f',float(val))
            return
        if op2 in (0x2C,0x2D):  # cvttss2si / cvtss2si
            if repne: f = struct.unpack('<d',rd128()[:8])[0]
            else: f = struct.unpack('<f',rd128()[:4])[0]
            self.set_reg(r, 8 if rex&8 else 4, int(f), bool(rex)); return
        if op2 == 0xC6:  # shufps-ish: lane0 keep, no-op approx
            self.fetch(1); return
        if op2 == 0x6E:  # movd/movq xmm, r/m
            sz = 8 if rex&8 else 4
            self.xmm[r][:] = self.rm_read(k,v,sz,bool(rex)).to_bytes(8,'little')+bytes(8); return
        if op2 in (0x7E,0xD6):  # movd/movq r/m, xmm
            sz = 8 if rex&8 or op2==0xD6 else 4
            self.rm_write(k,v,sz,int.from_bytes(bytes(self.xmm[r][:8]),'little'),bool(rex)); return
        if op2 in (0x12,0x16):  # movlps/movhps load half
            half = 0 if op2==0x12 else 8
            data = rd128()[:8] if k=='m' else bytes(self.xmm[v][:8])
            self.xmm[r][half:half+8] = data; return
        if op2 in (0x13,0x17):
            half = 0 if op2==0x13 else 8
            if k=='m': self.phys_write(v, bytes(self.xmm[r][half:half+8]))
            return
        if op2 in (0x54,0x55,0x56,0xDB,0xDF):
            a = bytes(self.xmm[r]); b = rd128()
            if op2 in (0x54,0xDB): res = bytes(x&y for x,y in zip(a,b))
            elif op2 == 0x55: res = bytes((~x)&y for x,y in zip(a,b))
            else: res = bytes(x|y for x,y in zip(a,b))
            self.xmm[r][:] = res; return
        if op2 == 0x51:  # sqrtss/sd
            import math
            fmt = '<d' if repne else '<f'; sz = 8 if repne else 4
            f = struct.unpack(fmt, rd128()[:sz])[0]
            self.xmm[r][:sz] = struct.pack(fmt, math.sqrt(f) if f>=0 else float('nan')); return
        if op2 == 0x5A:  # cvtss2sd / cvtsd2ss
            if rep:  # F3: ss->sd
                f = struct.unpack('<f',rd128()[:4])[0]; self.xmm[r][:8] = struct.pack('<d',f)
            elif repne:
                f = struct.unpack('<d',rd128()[:8])[0]; self.xmm[r][:4] = struct.pack('<f',f)
            return
        if op2 in (0x2E,0x2F):  # ucomiss/comiss
            fmt = '<d' if op66 else '<f'; sz = 8 if op66 else 4
            a = struct.unpack(fmt,bytes(self.xmm[r][:sz]))[0]
            b = struct.unpack(fmt,rd128()[:sz])[0]
            self.rflags &= ~(CF|ZF|PF|SF|OF|AF)
            if a != a or b != b: self.rflags |= ZF|PF|CF
            elif a < b: self.rflags |= CF
            elif a == b: self.rflags |= ZF
            return
        if op2 in (0x14,0x15): return  # unpck: approx no-op lane0
        if op2 in (0xE7,0xF7):  # movnt/maskmov approx store
            wr128(bytes(self.xmm[r])); return
        if op2 == 0x50:  # movmskps/pd
            a = bytes(self.xmm[r])
            if op66: v = ((a[7]>>7)&1) | (((a[15]>>7)&1)<<1)
            else: v = sum(((a[4*i+3]>>7)&1)<<i for i in range(4))
            self.set_reg(r,4,v,bool(rex)); return
        if op2 == 0xD7:  # pmovmskb
            a = bytes(self.xmm[r]); v = sum(((a[i]>>7)&1)<<i for i in range(16))
            self.set_reg(r,4,v,bool(rex)); return
        # integer SSE lane ops
        a = bytes(self.xmm[r]); b = rd128()
        def lanes(data, sz): return [int.from_bytes(data[i:i+sz],'little') for i in range(0,16,sz)]
        def pack(vals, sz):
            return b''.join((v & ((1<<(8*sz))-1)).to_bytes(sz,'little') for v in vals)
        if op2 in (0x6C,0x6D):  # punpckqdq/hqdq
            la, lb = lanes(a,8), lanes(b,8)
            res = [la[0],lb[0]] if op2==0x6C else [la[1],lb[1]]
            self.xmm[r][:] = pack(res,8); return
        if 0x60 <= op2 <= 0x6B:  # punpck/pack family (approx lane interleave)
            sz = {0x60:1,0x61:2,0x62:4,0x68:1,0x69:2,0x6A:4}.get(op2,2)
            la, lb = lanes(a,sz), lanes(b,sz); half = len(la)//2
            if op2 in (0x60,0x61,0x62): src_a, src_b = la[:half], lb[:half]
            elif op2 in (0x68,0x69,0x6A): src_a, src_b = la[half:], lb[half:]
            else: src_a, src_b = la[:half], lb[:half]
            res = []
            for x,y in zip(src_a,src_b): res += [x,y]
            self.xmm[r][:] = pack(res[:16//sz],sz); return
        if op2 == 0x70:  # pshufd
            imm = self.fetch(1); lb = lanes(b,4)
            self.xmm[r][:] = pack([lb[(imm>>(2*i))&3] for i in range(4)],4); return
        if op2 in (0x71,0x72,0x73):  # shift imm by lane size
            imm = self.fetch(1); sub = r & 7
            sz = {0x71:2,0x72:4,0x73:8}[op2]
            vals = lanes(bytes(self.xmm[v]) if k=='r' else b, sz)
            if sub == 2: vals = [x>>imm for x in vals]
            elif sub == 4: vals = [(x-(1<<(8*sz)) if x>>(8*sz-1) else x)>>imm for x in vals]
            elif sub == 6: vals = [x<<imm for x in vals]
            self.xmm[v if k=='r' else r][:] = pack(vals,sz); return
        lane_sz = {0x74:1,0x75:2,0x76:4,0xD8:1,0xD9:2,0xDA:1,0xDC:1,0xDD:2,0xDE:1,0xE8:1,0xE9:2,0xEA:1,0xEB:4,0xEC:1,0xED:2,0xEE:1,0xF8:1,0xF9:2,0xFA:1,0xFB:4,0xFC:1,0xFD:2,0xFE:4,0xD4:8,0xF4:2,0xE4:2,0xE5:2,0xF5:2}
        if op2 in lane_sz:
            sz = lane_sz[op2]; la, lb = lanes(a,sz), lanes(b,sz); mask=(1<<(8*sz))-1
            if op2 in (0x74,0x75,0x76): res=[mask if x==y else 0 for x,y in zip(la,lb)]
            elif op2 in (0xFC,0xFD,0xFE,0xF8,0xF9,0xFA,0xFB): res=[x-y for x,y in zip(la,lb)]
            elif op2 in (0xD4,): res=[x+y for x,y in zip(la,lb)]
            elif op2 in (0xE4,0xF5): res=[x*y for x,y in zip(la,lb)]
            elif op2 == 0xE5: res=[(x*y)>>16 for x,y in zip(la,lb)]
            else: res=[x+y for x,y in zip(la,lb)]
            self.xmm[r][:] = pack(res,sz); return
        if op2 in (0xD1,0xD2,0xD3,0xE1,0xE2,0xF1,0xF2,0xF3):
            sz = {0xD1:2,0xD2:4,0xD3:8,0xE1:2,0xE2:4,0xF1:2,0xF2:4,0xF3:8}[op2]
            cnt = int.from_bytes(b[:8],'little')
            vals = lanes(a,sz)
            if op2 in (0xD1,0xD2,0xD3): vals=[x>>cnt if cnt<8*sz else 0 for x in vals]
            elif op2 in (0xE1,0xE2): vals=[((x-(1<<(8*sz)) if x>>(8*sz-1) else x)>>cnt) for x in vals]
            else: vals=[x<<cnt for x in vals]
            self.xmm[r][:] = pack(vals,sz); return
        raise Stop(f'unsupported SSE 0f {op2:02x} at {pc0:#x}')

    # ---------- output ----------
    def dump_ppm(self, path):
        w,h = (MODES[self.vesa_mode] if self.vesa_mode else (FB_W,FB_H))
        with open(path,'wb') as f:
            f.write(f'P6\n{w} {h}\n255\n'.encode())
            fb = self.fb
            out = bytearray(w*h*3)
            # BGRA -> RGB, pitch may exceed w*4 in smaller modes (we keep FB_PITCH)
            for y in range(h):
                src = y*FB_PITCH; dst = y*w*3
                row = fb[src:src+w*4]
                out[dst:dst+w*3:3] = row[2::4][:w]
                out[dst+1:dst+w*3:3] = row[1::4][:w]
                out[dst+2:dst+w*3:3] = row[0::4][:w]
            f.write(out)
    def dump_png(self, path):
        import zlib
        w,h = (MODES[self.vesa_mode] if self.vesa_mode else (FB_W,FB_H))
        raw = bytearray()
        for y in range(h):
            raw.append(0)
            row = self.fb[y*FB_PITCH:y*FB_PITCH+w*4]
            line = bytearray(w*3)
            line[0::3]=row[2::4][:w]; line[1::3]=row[1::4][:w]; line[2::3]=row[0::4][:w]
            raw += line
        def chunk(t,d):
            c=t+d; return len(d).to_bytes(4,'big')+c+zlib.crc32(c).to_bytes(4,'big')
        png=b'\x89PNG\r\n\x1a\n'
        png+=chunk(b'IHDR',w.to_bytes(4,'big')+h.to_bytes(4,'big')+bytes([8,2,0,0,0]))
        png+=chunk(b'IDAT',zlib.compress(bytes(raw),6))
        png+=chunk(b'IEND',b'')
        open(path,'wb').write(png)
    def state(self):
        names = ['rax','rcx','rdx','rbx','rsp','rbp','rsi','rdi','r8','r9','r10','r11','r12','r13','r14','r15']
        return {'mode':self.mode,'rip':hex(self.rip),'insns':self.insns,
                'stop':self.stop_reason,'ticks':self.ticks,
                'regs':{n:hex(self.reg[i]) for i,n in enumerate(names)},
                'serial_bytes':len(self.serial_out)}

def boot_image(path, disk_path=None, max_insns=50_000_000, time_limit=60,
               serial_in=b'', trace=False, ram_mb=64, vesa_max=(1280,1024)):
    img = open(path,'rb').read()
    disk = open(disk_path,'rb').read() if disk_path else None
    m = Machine(ram_mb=ram_mb, disk=disk, serial_in=serial_in, trace=trace, vesa_max=vesa_max)
    m.load(0x7c00, img)          # El Torito no-emulation loads whole image
    m.reg[RDX] = 0xE0            # boot drive-ish
    m.run(max_insns=max_insns, time_limit=time_limit)
    return m

if __name__ == '__main__':
    import argparse, json
    ap = argparse.ArgumentParser(description='AIOS VComputer v1 — own virtual computer')
    ap.add_argument('image', help='boot image (boot sector + kernel)')
    ap.add_argument('--disk', help='ATA disk image (state)')
    ap.add_argument('--max-insns', type=int, default=50_000_000)
    ap.add_argument('--time', type=float, default=60)
    ap.add_argument('--serial-in', default='')
    ap.add_argument('--ppm', help='dump framebuffer to PPM')
    ap.add_argument('--trace', action='store_true')
    ap.add_argument('--ram-mb', type=int, default=64)
    ap.add_argument('--vesa', default='1280x1024', help='max VESA mode offered, e.g. 800x600')
    a = ap.parse_args()
    m = boot_image(a.image, a.disk, a.max_insns, a.time,
                   a.serial_in.encode().decode('unicode_escape').encode(), a.trace, a.ram_mb, tuple(int(x) for x in a.vesa.split('x')))
    sys.stdout.write(m.serial_out.decode('utf-8','replace'))
    print('\n--- VComputer state ---')
    print(json.dumps(m.state(), indent=1))
    if a.ppm: m.dump_ppm(a.ppm); print('framebuffer ->', a.ppm)
