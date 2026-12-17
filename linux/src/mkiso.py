#!/usr/bin/env python3
"""Minimal ISO9660 + El Torito + isohybrid writer (no xorriso needed).
Usage: mkiso.py <iso-root-dir> <output.iso> <isohdpfx.bin>
Boot image must be at isolinux/isolinux.bin in the tree.
Names are uppercased, ISO9660 level-2 (31 chars), files get ;1.
"""
import os, struct, sys, datetime

SECTOR = 2048

def both16(v): return struct.pack('<H', v) + struct.pack('>H', v)
def both32(v): return struct.pack('<I', v) + struct.pack('>I', v)

def iso_name(name, is_dir):
    n = name.upper().replace('-', '_').replace('+', '_')
    n = ''.join(c if c.isalnum() or c in '._' else '_' for c in n)
    if is_dir:
        return n.replace('.', '_')[:31].encode()
    if '.' in n:
        base, ext = n.rsplit('.', 1)
        n = base[:27] + '.' + ext[:3]
    return (n[:29] + ';1').encode()

class Node:
    def __init__(self, name, path, is_dir):
        self.name, self.path, self.is_dir = name, path, is_dir
        self.children = []
        self.lba = 0
        self.size = 0 if is_dir else os.path.getsize(path)
        self.parent = None

def scan(path, name=''):
    node = Node(name, path, True)
    for entry in sorted(os.listdir(path)):
        p = os.path.join(path, entry)
        if os.path.isdir(p):
            child = scan(p, entry)
        else:
            child = Node(entry, p, False)
        child.parent = node
        node.children.append(child)
    return node

def dir_record(lba, size, flags, name_bytes):
    ln = 33 + len(name_bytes) + (0 if len(name_bytes) % 2 else 1)
    rec = bytearray(ln)
    rec[0] = ln
    rec[2:10] = both32(lba)
    rec[10:18] = both32(size)
    now = datetime.datetime(2026, 12, 17)
    rec[18:25] = bytes([now.year-1900, now.month, now.day, 0, 0, 0, 0])
    rec[25] = flags
    rec[28:32] = both16(1)
    rec[32] = len(name_bytes)
    rec[33:33+len(name_bytes)] = name_bytes
    return bytes(rec)

def dir_data(node):
    out = bytearray()
    out += dir_record(node.lba, node.size, 2, b'\x00')
    parent = node.parent or node
    out += dir_record(parent.lba, parent.size, 2, b'\x01')
    for c in node.children:
        rec = dir_record(c.lba, c.size, 2 if c.is_dir else 0,
                         iso_name(c.name, c.is_dir))
        # records must not cross sector boundary
        if (len(out) % SECTOR) + len(rec) > SECTOR:
            out += b'\x00' * (SECTOR - len(out) % SECTOR)
        out += rec
    out += b'\x00' * ((SECTOR - len(out) % SECTOR) % SECTOR)
    return bytes(out)

def main():
    root_dir, out_path, mbr_path = sys.argv[1], sys.argv[2], sys.argv[3]
    root = scan(root_dir)
    dirs, files = [], []
    def walk(n):
        if n.is_dir:
            dirs.append(n)
            for c in n.children: walk(c)
        else:
            files.append(n)
    walk(root)
    # layout: 16 PVD,17 bootrec,18 term,19 Lpath,20 Mpath,21.. dirs,files,bootcat
    lba = 21
    for d in dirs:
        # size depends on children names only; compute with placeholder lbas
        d.size = SECTOR
        d.lba = lba; lba += 1
    for d in dirs:  # fix sizes now lbas known (records fixed-length)
        d.size = len(dir_data(d))
    # re-layout if any dir >1 sector
    lba = 21
    for d in dirs:
        d.lba = lba; lba += d.size // SECTOR
    for f in files:
        f.lba = lba
        lba += max(1, (f.size + SECTOR - 1) // SECTOR)
    bootcat_lba = lba; lba += 1
    total = lba
    isolinux = next(f for f in files
                    if f.name == 'isolinux.bin' and f.parent.name == 'isolinux')

    # path tables
    def path_table(big_endian):
        out = bytearray()
        for i, d in enumerate(dirs):
            name = b'\x00' if d is root else iso_name(d.name, True)
            parent_idx = dirs.index(d.parent) + 1 if d.parent else 1
            out.append(len(name)); out.append(0)
            out += struct.pack('>I' if big_endian else '<I', d.lba)
            out += struct.pack('>H' if big_endian else '<H', parent_idx)
            out += name
            if len(name) % 2: out.append(0)
        return bytes(out)
    lpath, mpath = path_table(False), path_table(True)

    def volume_descriptor(kind, extra=b''):
        d = bytearray(SECTOR)
        d[0] = kind; d[1:6] = b'CD001'; d[6] = 1
        d[7:7+len(extra)] = extra
        return d

    pvd = volume_descriptor(1)
    pvd[40:72] = b'AIVM_V1'.ljust(32, b' ')
    pvd[80:88] = both32(total)
    pvd[120:124] = both16(1); pvd[124:128] = both16(1)
    pvd[128:132] = both16(SECTOR)
    pvd[132:140] = both32(len(lpath))
    struct.pack_into('<I', pvd, 140, 19)
    struct.pack_into('>I', pvd, 148, 20)
    pvd[156:156+34] = dir_record(root.lba, root.size, 2, b'\x00')
    ts = b'2026121700000000\x00'
    for off in (813, 830, 847, 864):
        pvd[off:off+17] = ts
    pvd[881] = 1

    bootrec = volume_descriptor(0)
    bootrec[7:39] = b'EL TORITO SPECIFICATION'.ljust(32, b'\x00')
    struct.pack_into('<I', bootrec, 71, bootcat_lba)

    # boot catalog
    cat = bytearray(SECTOR)
    cat[0] = 1; cat[1] = 0  # validation, x86
    cat[28] = 0x55; cat[29] = 0xAA
    words = struct.unpack('<16H', bytes(cat[:32]))
    struct.pack_into('<H', cat, 28, 0)  # checksum field is bytes 28-29? no:
    # El Torito: checksum at bytes 28-29, key bytes 30-31 = 0x55,0xAA
    cat[30] = 0x55; cat[31] = 0xAA
    s = sum(struct.unpack('<16H', bytes(cat[:32]))) & 0xFFFF
    struct.pack_into('<H', cat, 28, (-s) & 0xFFFF)
    e = 32
    cat[e] = 0x88; cat[e+1] = 0  # bootable, no emulation
    struct.pack_into('<H', cat, e+2, 0)       # load segment
    cat[e+4] = 0                              # system type
    struct.pack_into('<H', cat, e+6, 4)       # sector count (virtual 512B)
    struct.pack_into('<I', cat, e+8, isolinux.lba)

    with open(out_path, 'wb') as out:
        # system area + isohybrid MBR
        mbr = bytearray(SECTOR)
        with open(mbr_path, 'rb') as fh:
            code = fh.read(432)
        mbr[:len(code)] = code
        part = 446
        mbr[part] = 0x80
        mbr[part+1:part+4] = bytes([0, 2, 0])
        mbr[part+4] = 0x17
        mbr[part+5:part+8] = bytes([255, 255, 255])
        struct.pack_into('<I', mbr, part+8, 0)
        struct.pack_into('<I', mbr, part+12, total * 4)
        mbr[510] = 0x55; mbr[511] = 0xAA
        out.write(mbr)
        out.write(b'\x00' * SECTOR * 15)
        out.write(pvd); out.write(bootrec)
        out.write(volume_descriptor(255))
        out.write(lpath.ljust(SECTOR, b'\x00'))
        out.write(mpath.ljust(SECTOR, b'\x00'))
        for d in dirs:
            data = dir_data(d)
            assert len(data) == d.size
            out.write(data)
        for f in files:
            with open(f.path, 'rb') as fh:
                data = fh.read()
            if f is isolinux:
                # boot info table at offset 8: PVD lba, file lba, len, cksum
                data = bytearray(data)
                struct.pack_into('<IIII', data, 8, 16, f.lba, f.size, 0)
                # isolinux verifies bi_csum == sum of dwords from byte 64
                cksum = 0
                for i in range(64, len(data) - 3, 4):
                    cksum = (cksum + struct.unpack_from('<I', data, i)[0]) & 0xFFFFFFFF
                struct.pack_into('<I', data, 20, cksum)
                data = bytes(data)
            out.write(data)
            pad = (SECTOR - len(data) % SECTOR) % SECTOR
            out.write(b'\x00' * pad)
        out.write(cat)
    print(f"ISO {out_path}: {total} sectors, {total*SECTOR} bytes, "
          f"isolinux LBA {isolinux.lba}, bootcat LBA {bootcat_lba}")

if __name__ == '__main__':
    main()
