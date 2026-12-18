#!/usr/bin/env python3
"""AIOS v1 verify: boot ISO in QEMU (e1000 user-net + ATA state disk),
exercise net/DHCP/DNS/HTTP, self-training, AI, program creation, mouse
click injection, screenshot, reboot persistence. Receipts -> boot-log-v1.txt"""
import subprocess,os,time,select,socket,threading
from http.server import BaseHTTPRequestHandler,HTTPServer
ROOT=os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
Q=os.path.expanduser('~/workspace/tools/qemu-root/usr/bin/qemu-system-x86_64')
env=dict(os.environ);r=os.path.expanduser('~/workspace/tools/qemu-root')
env['LD_LIBRARY_PATH']=r+'/usr/lib/x86_64-linux-gnu:'+r+'/lib/x86_64-linux-gnu'
env['QEMU_MODULE_DIR']=r+'/usr/lib/x86_64-linux-gnu/qemu'
class H(BaseHTTPRequestHandler):
    def do_GET(self):
        body=b"<html><head><title>AIOS Host</title></head><body><h1>AIOS-V1-HOST-PAGE</h1><p>Hello from the host server. The AIOS browser fetched this page over its own TCP stack.</p></body></html>"
        self.send_response(200);self.send_header('Content-Type','text/html')
        self.send_header('Content-Length',str(len(body)));self.end_headers()
        self.wfile.write(body)
    def log_message(self,*a): pass
srv=HTTPServer(('127.0.0.1',18080),H)
import urllib.request
class P(BaseHTTPRequestHandler):
    def do_GET(self):
        try:
            data=urllib.request.urlopen(self.path,timeout=15).read()
            self.send_response(200);self.send_header('Content-Type','text/html')
            self.send_header('Content-Length',str(len(data)));self.end_headers()
            self.wfile.write(data)
        except Exception as e:
            self.send_response(502);self.end_headers();self.wfile.write(str(e).encode())
    def log_message(self,*a): pass
psrv=HTTPServer(('127.0.0.1',18081),P)
threading.Thread(target=psrv.serve_forever,daemon=True).start()
threading.Thread(target=srv.serve_forever,daemon=True).start()
state='/tmp/aios-state-test.img'
with open(state,'wb') as f: f.write(b'\0'*(1024*1024))
mon='/tmp/aios-v1-mon.sock'
try: os.unlink(mon)
except FileNotFoundError: pass
p=subprocess.Popen([Q,'-m','256','-cdrom',ROOT+'/build/aios-v1.iso',
 '-drive',f'file={state},format=raw,if=ide,index=0',
 '-netdev','user,id=n0','-device','e1000,netdev=n0,romfile=',
 '-serial','stdio','-display','none','-monitor',f'unix:{mon},server,nowait',
 '-L',r+'/usr/share/qemu','-L',r+'/usr/share/seabios'],
 stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,env=env)
out=b''
def drain(sec):
    global out;end=time.time()+sec
    while time.time()<end:
        rl,_,_=select.select([p.stdout],[],[],0.2)
        if rl:
            d=os.read(p.stdout.fileno(),8192)
            if not d: break
            out+=d
def cmd(c,wait=2.0):
    p.stdin.write(c.encode()+b'\n');p.stdin.flush();drain(wait)
drain(6)
for c,w in [('help',1.5),('net status',1),('ping 10.0.2.2',3),
            ('dns example.com',4),('http 10.0.2.2:18080 /',6),
            ('proxy 10.0.2.2:18081',1),('http example.com /',12),('proxy off',1),('train 20000',8),
            ('aigen the ledger is',3),('ai what is the ledger?',6),
            ('asmfull',1.5),('run user',1.5),
            ('ls',1),('cat README.txt',1),('write note.txt hello-from-aios-fs',1),
            ('mkdir projects',1),('write projects/idea.txt exceptional',1),
            ('cat note.txt',1),('rm projects/idea.txt',1),('ls',1),
            ('ledger add PERSIST-MARKER-V1',1),('theme 1',1),('disk',1),('save',1)]:
    cmd(c,w)
# mouse injection: clamp to 0,0 then move to Browser dock icon, click
try:
    s=socket.socket(socket.AF_UNIX);s.connect(mon);time.sleep(0.3)
    s.recv(4096)
    # query resolution from log later; move far up-left then to icon
    for _ in range(8):
        s.sendall(b'mouse_move -25 0\n');time.sleep(0.25)
    for _ in range(18):
        s.sendall(b'mouse_move 0 25\n');time.sleep(0.25)
    s.sendall(b'mouse_move -3 8\n');time.sleep(0.5)
    s.sendall(b'mouse_button 1\n');time.sleep(0.4)
    s.sendall(b'mouse_button 0\n');time.sleep(0.8)
    drain(1.5)
    s.sendall(b'screendump /tmp/aios-v1-screen.ppm\n');time.sleep(1.5)
    s.close()
except Exception as e:
    print('monitor error',e)
drain(1)
cmd('reboot',7)
for c,w in [('ls',1.5),('cat note.txt',1),('cat editor.txt',1),('disk',1.5),('ledger export',2),('run user',1.5),
            ('train 2000',5),('net status',1)]:
    cmd(c,w)
cmd('halt',1.5)
p.terminate()
txt=out.decode(errors='replace')
open(ROOT+'/build/boot-log-v1.txt','w').write(txt)
print(txt)
print('---CHECKS---')
checks=['AIOS v1 BOOT','READY','GUI desktop','DHCP lease ip=10.0.2.15',
 'ping reply from 10.0.2.2','DNS example.com ->',
 'AIOS-V1-HOST-PAGE','Example Domain','TRAIN DONE','loss_first=','AIGEN>',
 'AI>','asmfull ok','5050','PERSIST-MARKER-V1','hello-from-aios-fs','README.txt','projects',
 'state disk: boot #2','weights=loaded','GUI open Browser']
for k in checks:
    print(k,'PASS' if k in txt else 'FAIL')
import re
m=re.findall(r'TRAIN step=\d+ loss=([0-9.]+)',txt)
print('train losses',m[:3],'...',m[-3:] if m else [])
if len(m)>=2:
    print('loss decreased','PASS' if float(m[-1])<float(m[0]) else 'FAIL')
print('screenshot bytes',os.path.getsize('/tmp/aios-v1-screen.ppm')
      if os.path.exists('/tmp/aios-v1-screen.ppm') else 0)
srv.shutdown()
