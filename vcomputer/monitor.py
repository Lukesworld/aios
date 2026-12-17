#!/usr/bin/env python3
"""VComputer monitor — one clean surface: machine, devices, network, state.
Usage: monitor.py [boot.img] [--disk state.img] [--vesa 800x600]
       monitor.py --devices
"""
import sys, argparse
from vcomputer import Machine, boot_image
from devices import DEVICE_MAP

def devices():
    print("\n  AIOS VComputer — virtual everything\n")
    w = max(len(d[0]) for d in DEVICE_MAP)
    for name, iface, status in DEVICE_MAP:
        print(f"  {name:<{w}}  {iface:<28}  {status}")
    print()

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('image', nargs='?')
    ap.add_argument('--disk'); ap.add_argument('--vesa', default='800x600')
    ap.add_argument('--devices', action='store_true')
    ap.add_argument('--time', type=float, default=120)
    ap.add_argument('--serial-in', default='')
    a = ap.parse_args()
    if a.devices or not a.image:
        devices(); return
    print("\n  AIOS VComputer — our own virtual computer (not QEMU)\n")
    m = boot_image(a.image, a.disk, 300_000_000, a.time,
                   a.serial_in.encode().decode('unicode_escape').encode(),
                   False, 64, tuple(int(x) for x in a.vesa.split('x')))
    sys.stdout.write(m.serial_out.decode('utf-8','replace'))
    st = m.state()
    print(f"\n  ── machine ──  mode {st['mode']}-bit · {st['insns']:,} instructions"
          f" · stop: {st['stop']}")
    if m.nic:
        print(f"  ── network ──  e1000 tx {m.nic.frames_tx} rx {m.nic.frames_rx}"
              f" · LAN {', '.join(m.nic.log) or 'idle'}")
        for line in m.nic.nat_log: print(f"                 NAT: {line}")
    print(f"  ── display ──  VESA {hex(m.vesa_mode) if m.vesa_mode else 'none'}"
          f" · framebuffer {len(m.fb)//1024} KiB\n")

if __name__ == '__main__':
    main()
