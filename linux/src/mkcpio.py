#!/usr/bin/env python3
"""Deterministic newc cpio writer for initramfs. Usage: mkcpio.py <rootfs> <out.cpio>"""
import os, stat, sys

def entry(name, mode, data=b'', rdev=0, ino=[0]):
    ino[0] += 1
    name_b = name.encode() + b'\x00'
    fields = [ino[0], mode, 0, 0, 1, 0, len(data), 0, 0,
              (rdev >> 8) & 0xFF, rdev & 0xFF, len(name_b), 0]
    hdr = b'070701' + b''.join(b'%08x' % f for f in fields)
    out = hdr + name_b
    out += b'\x00' * ((4 - len(out) % 4) % 4)
    out += data
    out += b'\x00' * ((4 - len(data) % 4) % 4)
    return out

root, out_path = sys.argv[1], sys.argv[2]
chunks = [entry('dev', 0o40755),
          entry('dev/console', 0o20600, rdev=(5 << 8) | 1),
          entry('dev/null', 0o20666, rdev=(1 << 8) | 3),
          entry('dev/tty', 0o20666, rdev=(5 << 8) | 0)]
for dirpath, dirnames, filenames in os.walk(root):
    dirnames.sort()
    for name in sorted(dirnames + filenames):
        p = os.path.join(dirpath, name)
        rel = os.path.relpath(p, root)
        st = os.lstat(p)
        if stat.S_ISLNK(st.st_mode):
            chunks.append(entry(rel, 0o120777, os.readlink(p).encode()))
        elif stat.S_ISDIR(st.st_mode):
            if rel != 'dev':
                chunks.append(entry(rel, 0o40000 | (st.st_mode & 0o777)))
        elif stat.S_ISREG(st.st_mode):
            with open(p, 'rb') as fh:
                chunks.append(entry(rel, 0o100000 | (st.st_mode & 0o777), fh.read()))
chunks.append(entry('TRAILER!!!', 0))
data = b''.join(chunks)
data += b'\x00' * ((512 - len(data) % 512) % 512)
with open(out_path, 'wb') as fh:
    fh.write(data)
print(f"cpio {out_path}: {len(data)} bytes")
