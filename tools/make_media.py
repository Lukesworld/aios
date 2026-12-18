#!/usr/bin/env python3
"""Generate AIOS v2 photographic test media deterministically.
Procedural sunset landscape (no external assets): JPEG + PNG + BMP stills
and an MJPEG clip (custom container: 'AIOSMJ1' + w,h,fps,count + frame
lengths + JPEG frames). Outputs build/media/*."""
import os, math, random, struct
from PIL import Image, ImageDraw, ImageFilter
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, 'build', 'media')
os.makedirs(OUT, exist_ok=True)
random.seed(20261217)

def lerp(a, b, t): return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))

def landscape(w, h, sun_t=0.62, phase=0.0):
    img = Image.new('RGB', (w, h))
    px = img.load()
    horizon = int(h * 0.62)
    sun_x, sun_y = int(w * sun_t), int(horizon - h * 0.16)
    for y in range(h):
        if y < horizon:
            t = y / horizon
            base = lerp((24, 32, 92), (255, 138, 76), t ** 1.6)
            if t > 0.72: base = lerp(base, (255, 196, 110), (t - 0.72) / 0.28)
        else:
            t = (y - horizon) / max(1, h - horizon)
            base = lerp((255, 150, 84), (16, 42, 92), t ** 0.8)
        for x in range(w):
            dx, dy = x - sun_x, y - sun_y
            d = math.sqrt(dx * dx + dy * dy)
            glow = max(0.0, 1.0 - d / (w * 0.42)) ** 2.2
            r, g, b = base
            r = min(255, int(r + glow * 190)); g = min(255, int(g + glow * 110))
            b = min(255, int(b + glow * 30))
            if y >= horizon:  # sun reflection column + shimmer
                col = max(0.0, 1.0 - abs(x - sun_x) / (w * 0.055))
                shim = 0.55 + 0.45 * math.sin(y * 0.55 + phase * 6 + math.sin(x * 0.08) * 2)
                r = min(255, int(r + col * shim * 150))
                g = min(255, int(g + col * shim * 80))
            px[x, y] = (r, g, b)
    d = ImageDraw.Draw(img, 'RGBA')
    # sun disc
    sr = int(h * 0.075)
    d.ellipse([sun_x - sr, sun_y - sr, sun_x + sr, sun_y + sr],
              fill=(255, 232, 170, 255))
    # mountain layers
    for layer, (base_y, amp, col, seed) in enumerate([
            (0.60, 0.16, (74, 62, 112, 235), 7),
            (0.63, 0.11, (44, 44, 86, 245), 13),
            (0.66, 0.07, (22, 30, 58, 255), 29)]):
        rnd = random.Random(seed)
        pts = [(0, h)]
        x = 0
        while x <= w:
            peak = base_y - rnd.uniform(0.25, 1.0) * amp
            pts.append((x, int(h * peak)))
            x += rnd.randint(w // 14, w // 7)
        pts.append((w, h))
        d.polygon(pts, fill=col)
        if layer == 2:  # foreground shore
            d.rectangle([0, int(h * 0.90), w, h], fill=(10, 16, 34, 255))
    # birds
    for i in range(7):
        bx = int(w * (0.14 + i * 0.055) + phase * w * 0.10)
        by = int(h * (0.20 + 0.03 * math.sin(i * 2.1 + phase * 9)))
        s = max(3, w // 130)
        d.line([bx - s, by, bx, by - s // 2], fill=(20, 20, 40, 255), width=2)
        d.line([bx, by - s // 2, bx + s, by], fill=(20, 20, 40, 255), width=2)
    img = img.filter(ImageFilter.GaussianBlur(0.6))
    # fine grain for photo feel
    noise = Image.effect_noise((w, h), 7).convert('L')
    img = Image.blend(img, Image.merge('RGB', (noise, noise, noise)), 0.045)
    return img

photo = landscape(1024, 640)
photo.save(OUT + '/sunset.jpg', quality=82)
photo.resize((800, 500)).save(OUT + '/sunset.png', optimize=True)
photo.resize((480, 300)).save(OUT + '/sunset.bmp')
# MJPEG clip: sun sets, birds cross, water shimmers
frames = []
for i in range(36):
    t = i / 35
    fr = landscape(320, 180, sun_t=0.40 + t * 0.34, phase=t)
    import io
    buf = io.BytesIO(); fr.save(buf, 'JPEG', quality=68)
    frames.append(buf.getvalue())
with open(OUT + '/clip.mjpeg', 'wb') as f:
    f.write(b'AIOSMJ1\0')
    f.write(struct.pack('<IIII', 320, 180, 12, len(frames)))
    for fr in frames: f.write(struct.pack('<I', len(fr)))
    for fr in frames: f.write(fr)
for name in sorted(os.listdir(OUT)):
    print(name, os.path.getsize(OUT + '/' + name))
