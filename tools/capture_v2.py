#!/usr/bin/env python3
"""AIOS v2 sequential screenshots: welcome -> desktop -> every app ->
palette -> maximised -> clean desktop. QEMU monitor screendump."""
import subprocess, os, time, select, socket, threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from PIL import Image
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = ROOT + '/screenshots-v2'
os.makedirs(OUT, exist_ok=True)
Q = os.path.join(os.environ.get('AIOS_QEMU_ROOT', os.path.expanduser('~/workspace/tools/qemu-root')),'usr/bin/qemu-system-x86_64')
r = os.environ.get('AIOS_QEMU_ROOT', os.path.expanduser('~/workspace/tools/qemu-root'))
env = dict(os.environ)
env['LD_LIBRARY_PATH'] = r + '/usr/lib/x86_64-linux-gnu:' + r + '/lib/x86_64-linux-gnu'
env['QEMU_MODULE_DIR'] = r + '/usr/lib/x86_64-linux-gnu/qemu'
class H(BaseHTTPRequestHandler):
    def do_GET(self):
        body = (b"<html><head><title>AIOS Host</title></head><body>"
                b"<h1>AIOS-V2-HOST-PAGE</h1><p>Hello from the host server. "
                b"The AIOS browser fetched this page over its own TCP stack "
                b"and wrapped every word inside the window, with spaces "
                b"exactly where they belong.</p></body></html>")
        self.send_response(200); self.send_header('Content-Type', 'text/html')
        self.send_header('Content-Length', str(len(body))); self.end_headers()
        self.wfile.write(body)
    def log_message(self, *a): pass
srv = HTTPServer(('127.0.0.1', 18080), H)
threading.Thread(target=srv.serve_forever, daemon=True).start()
state = '/tmp/aios-v2-state.img'
import shutil; shutil.copy(ROOT + '/build/state-v2.img', state)
mon = '/tmp/aios-v2-mon.sock'
try: os.unlink(mon)
except FileNotFoundError: pass
p = subprocess.Popen([Q, '-m', '192', '-cdrom', ROOT + '/build/aios-v2.iso',
    '-drive', f'file={state},format=raw,if=ide,index=0',
    '-netdev', 'user,id=n0', '-device', 'e1000,netdev=n0,romfile=',
    '-serial', 'stdio', '-display', 'none',
    '-monitor', f'unix:{mon},server,nowait',
    '-L', r + '/usr/share/qemu', '-L', r + '/usr/share/seabios'],
    stdin=subprocess.PIPE, stdout=subprocess.PIPE,
    stderr=subprocess.STDOUT, env=env)
out = b''
def drain(sec):
    global out; end = time.time() + sec
    while time.time() < end:
        rl, _, _ = select.select([p.stdout], [], [], 0.2)
        if rl:
            d = os.read(p.stdout.fileno(), 8192)
            if not d: break
            out += d
def cmd(c, wait=30):
    global out; mark = len(out)
    p.stdin.write(c.encode() + b'\n'); p.stdin.flush()
    end = time.time() + wait
    while time.time() < end:
        drain(0.4)
        if out[mark:].count(b'AIOS> ') >= 1 and b'OK' in out[mark:]:
            break
    drain(0.6)
    print(c, '->', out[mark:].decode(errors='replace')[-220:].replace('\n', ' | '))
s = None
def mon_cmd(c, wait=0.4):
    s.sendall(c.encode() + b'\n'); time.sleep(wait)
    s.setblocking(False)
    try:
        while s.recv(4096): pass
    except BlockingIOError: pass
    s.setblocking(True)
def shot(name, settle=1.4):
    drain(settle)
    ppm = f'{OUT}/{name}.ppm'
    mon_cmd(f'screendump {ppm}', 1.2)
    Image.open(ppm).convert('RGB').save(f'{OUT}/{name}.png')
    os.unlink(ppm)
    print(name, os.path.getsize(f'{OUT}/{name}.png'))
drain(7)
print('boot ready:', b'READY' in out, 'v2:', b'AIOS v2 BOOT' in out)
s = socket.socket(socket.AF_UNIX); s.connect(mon); time.sleep(0.3)
s.setblocking(False)
try:
    while s.recv(4096): pass
except BlockingIOError: pass
s.setblocking(True)
# park cursor bottom-right, out of the composition
for _ in range(20): mon_cmd('mouse_move 40 25')
drain(0.5)
shot('01-welcome')
cmd('begin')
shot('02-desktop', 0.6)          # welcome notification visible
cmd('http 10.0.2.2:18080 /')
cmd('ai what is the ledger?')
cmd('train 2000')
cmd('ls')
cmd('open terminal'); shot('03-terminal')
cmd('open browser');  shot('04-browser')
cmd('open editor');   shot('05-editor')
cmd('open files');    shot('06-files')
cmd('open qpu12');    shot('07-qpu12')
cmd('run qpu12');     shot('08-qpu12-result')
cmd('open ledger');   shot('09-ledger')
cmd('open ai');       shot('10-ai-assistant')
cmd('open settings'); shot('11-settings')
cmd('open about');    shot('12-about')
cmd('palette');       shot('13-palette')
cmd('palette train'); shot('14-palette-search')
cmd('palette')
cmd('open browser')
cmd('maximise');      shot('15-browser-maximised')
cmd('maximise')
cmd('open settings')
cmd('snap left');     shot('16-settings-snapped')
cmd('open photos');   shot('17-photos-jpeg')
cmd('photo photos/sunset.png'); shot('18-photos-png')
cmd('photo photos/sunset.bmp'); shot('19-photos-bmp')
cmd('open photos');   shot('20-photos-fullscreen-prep')
cmd('maximise');      shot('21-photo-fullscreen')
cmd('maximise')
cmd('video seek 18'); shot('22-video-paused')
cmd('video play')
shot('23-video-playing', 2.2)
cmd('video pause')
cmd('wallpaper photo')
cmd('desktop');       shot('24-photo-wallpaper')
cmd('wallpaper aurora')
cmd('desktop');       shot('25-desktop-clean')
cmd('notify Design is how it works')
shot('26-notification', 0.4)
cmd('open snake');time.sleep(1.5);shot('27-snake')
cmd('open calc');shot('28-calculator')
cmd('open paint');shot('29-paint')
cmd('open synth');shot('30-synth')
cmd('open terminal');cmd('crypto');cmd('ps');cmd('elf');cmd('qpu20 12');shot('31-capability-terminal')
cmd('halt')
try: p.wait(timeout=5)
except subprocess.TimeoutExpired: p.terminate()
open(OUT + '/capture-serial.log', 'wb').write(out)
srv.shutdown()
print('DONE')
