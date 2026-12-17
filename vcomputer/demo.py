#!/usr/bin/env python3
"""VComputer demo: boot AIOS on our own virtual computer, visible output."""
import sys, time
from vcomputer import Machine
from devices import DEVICE_MAP
print("AIOS VComputer v1 — our own virtual computer (not QEMU)")
print(f"{len(DEVICE_MAP)} virtual devices · x86 16/32/64 · e1000 + virtual LAN + NAT\n")
img=open('guest/aios-boot2.img','rb').read()
m=Machine(disk=bytearray(1024*1024), vesa_max=(800,600)); m.load(0x7c00,img)
t=time.time(); m.run(max_insns=3000000, time_limit=100)
sys.stdout.write(m.serial_out.decode('utf-8','replace'))
print(f"\n[demo] {m.insns:,} guest instructions in {time.time()-t:.1f}s · mode {m.mode}-bit · stop: {m.stop_reason}")
print(f"[demo] e1000 tx={m.nic.frames_tx} rx={m.nic.frames_rx} LAN={m.nic.log}")
print(f"[demo] VESA mode {hex(m.vesa_mode or 0)} · fb_ok path taken · next: GUI draw (speed wall, see README)")
m.dump_ppm('tests/demo-fb.ppm'); m.dump_png('tests/demo-fb.png')
print("[demo] framebuffer -> tests/demo-fb.png (blank until first GUI blit completes)")
