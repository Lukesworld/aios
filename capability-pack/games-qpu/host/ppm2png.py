#!/usr/bin/env python3
"""PPM (P6) -> PNG, stdlib only."""
import sys, zlib, struct

def convert(src, dst):
    data = open(src, 'rb').read()
    parts = data.split(b'\n', 3)
    assert parts[0] == b'P6', src
    w, h = map(int, parts[1].split())
    assert int(parts[2]) == 255
    px = parts[3][:w * h * 3]
    raw = b''.join(b'\x00' + px[y * w * 3:(y + 1) * w * 3] for y in range(h))
    def chunk(tag, body):
        c = struct.pack('>I', len(body)) + tag + body
        return c + struct.pack('>I', zlib.crc32(tag + body) & 0xffffffff)
    png = (b'\x89PNG\r\n\x1a\n'
           + chunk(b'IHDR', struct.pack('>IIBBBBB', w, h, 8, 2, 0, 0, 0))
           + chunk(b'IDAT', zlib.compress(raw, 6))
           + chunk(b'IEND', b''))
    open(dst, 'wb').write(png)
    print(f'{dst} {w}x{h} {len(png)} bytes')

if __name__ == '__main__':
    for p in sys.argv[1:]:
        convert(p, p.rsplit('.', 1)[0] + '.png')
