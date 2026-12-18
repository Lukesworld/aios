#!/usr/bin/env python3
"""Seed build/state-v2.img (4MiB): superblock + LedgerFS-lite directory
with default documents and photographic media (JPEG/PNG/BMP + MJPEG clip)
so Photos/Video load real files from the filesystem on first boot.
Boot count 0 in superblock -> first boot is #1 and shows Welcome."""
import os, struct
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
IMG = os.path.join(ROOT, 'build', 'state-v2.img')
SECT = 512
TOTAL = 8192  # 4MiB
img = bytearray(TOTAL * SECT)
def put32(off, v): img[off:off+4] = struct.pack('<I', v)
img[0:8] = b'AIOSST01'
put32(8, 1)      # version
put32(12, 0)     # boot_count (becomes 1)
put32(16, 0)     # ledger entries
put32(20, 0)     # weights
put32(24, 24768 * 4)
put32(28, 0)     # editor lines
put32(32, 0)     # program len
put32(36, 0)     # train steps
put32(40, 0)
put32(44, 0)     # theme
put32(48, 0)     # accent
put32(52, 1)     # network on
put32(56, 0)     # wallpaper aurora
files = [
    ('README.txt', b'AIOS filesystem on state disk.\nFiles survive reboot.\n'
                   b'Try: ls, cat README.txt, write note.txt hello, rm note.txt\n', 0),
    ('programs', b'', 1),
    ('documents', b'', 1),
    ('programs/list.txt', b'terminal browser editor files qpu12 ledger ai settings about photos video vm user\n', 0),
    ('documents/welcome.txt', b'Welcome to AIOS.\nOne stage, one focal point.\n'
                              b'Press backtick to search everything.\n'
                              b'Your files, ledger and AI weights persist here.\n', 0),
    ('documents/design.txt', b'AIOS design principles.\nSay no to clutter.\n'
                             b'Typography and spacing carry the hierarchy.\n'
                             b'Direct manipulation: drag, snap, maximise.\n'
                             b'No placeholder text. No clipped text.\n', 0),
    ('documents/notes.txt', b'Ideas live here.\nEdit from the shell: write documents/notes.txt your text\n', 0),
    ('photos', b'', 1),
    ('video', b'', 1),
]
for name, path in [('photos/sunset.jpg', 'build/media/sunset.jpg'),
                   ('photos/sunset.png', 'build/media/sunset.png'),
                   ('photos/sunset.bmp', 'build/media/sunset.bmp'),
                   ('video/clip.mjpeg', 'build/media/clip.mjpeg')]:
    with open(os.path.join(ROOT, path), 'rb') as f:
        files.append((name, f.read(), 0))
DIR_SECTOR, DATA_SECTOR = 330, 512
next_sector = DATA_SECTOR
for i, (name, data, typ) in enumerate(files):
    entry = DIR_SECTOR * SECT + i * 128
    nb = name.encode()[:31]
    img[entry:entry+len(nb)] = nb
    struct.pack_into('<I', img, entry + 32, len(data))
    if typ == 1:
        struct.pack_into('<I', img, entry + 36, 0)
    else:
        struct.pack_into('<I', img, entry + 36, next_sector)
        img[next_sector*SECT:next_sector*SECT+len(data)] = data
        next_sector += (len(data) + SECT - 1) // SECT
    img[entry + 40] = typ
    img[entry + 41] = 1
os.makedirs(os.path.dirname(IMG), exist_ok=True)
with open(IMG, 'wb') as f:
    f.write(img)
print('seeded', IMG, len(img), 'bytes, files', len(files),
      'data sectors used', next_sector - DATA_SECTOR)
