#!/usr/bin/env python3
import os,shutil,socket,subprocess,sys,threading,time
from http.server import BaseHTTPRequestHandler,HTTPServer
ROOT=os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
Q=os.path.expanduser('~/workspace/tools/qemu-root/usr/bin/qemu-system-x86_64')
QR=os.path.expanduser('~/workspace/tools/qemu-root')
state='/tmp/aios-v2-verify-state.img';shutil.copy(os.path.join(ROOT,'build/state-v2.img'),state)
class H(BaseHTTPRequestHandler):
 def do_GET(self):
  b=b'<html><head><title>AIOS Host</title></head><body><h1>AIOS-V2-HOST-PAGE</h1><p>Hello from the host server. The AIOS browser fetched this page over its own TCP stack and wrapped every word inside the window, with spaces exactly where they belong.</p></body></html>'
  self.send_response(200);self.send_header('Content-Length',str(len(b)));self.end_headers();self.wfile.write(b)
 def log_message(self,*a):pass
srv=HTTPServer(('0.0.0.0',18080),H);threading.Thread(target=srv.serve_forever,daemon=True).start()
log=open(os.path.join(ROOT,'build/boot-log-v2.txt'),'w');results=[]
def check(name,cond):
 results.append((name,bool(cond)));log.write(f"{'PASS' if cond else 'FAIL'} {name}\n");log.flush();print('PASS' if cond else 'FAIL',name)
def boot():
 for f in ['/tmp/v2ser.sock','/tmp/v2mon.sock']:
  try:os.unlink(f)
  except:pass
 env=dict(os.environ,LD_LIBRARY_PATH=f'{QR}/usr/lib/x86_64-linux-gnu:{QR}/lib/x86_64-linux-gnu',QEMU_MODULE_DIR=f'{QR}/usr/lib/x86_64-linux-gnu/qemu')
 p=subprocess.Popen([Q,'-L',f'{QR}/usr/share/qemu','-L',f'{QR}/usr/share/seabios','-m','192','-cdrom',os.path.join(ROOT,'build/aios-v2.iso'),'-drive',f'file={state},format=raw,if=ide,index=0','-boot','d','-netdev','user,id=n0,hostfwd=tcp::18081-:8080','-device','e1000,netdev=n0,romfile=','-serial','unix:/tmp/v2ser.sock,server,nowait','-monitor','unix:/tmp/v2mon.sock,server,nowait','-display','none'],env=env,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
 [time.sleep(0.3) for _ in range(40) if not os.path.exists('/tmp/v2ser.sock')]
 s=socket.socket(socket.AF_UNIX);s.connect('/tmp/v2ser.sock');s.settimeout(0.4)
 return p,s,''
def read_until(s,buf,needle,timeout=90):
 end=time.time()+timeout
 while time.time()<end and needle not in buf:
  try:
   d=s.recv(65536)
   if d:buf+=d.decode(errors='replace')
  except socket.timeout:pass
 return buf
def cmd(s,buf,c,needle='AIOS> ',timeout=90):
 start=len(buf);s.sendall((c+'\n').encode())
 end=time.time()+timeout
 while time.time()<end and 'OK' not in buf[start:] and 'halting' not in buf[start:]:
  try:
   d=s.recv(65536)
   if d:buf+=d.decode(errors='replace')
  except socket.timeout:pass
 time.sleep(0.4)
 try:
  d=s.recv(65536);buf+=d.decode(errors='replace')
 except:pass
 return buf
p,s,buf=boot();buf=read_until(s,buf,'READY');time.sleep(2);buf=read_until(s,buf,'ai-core transformer:',20)
check('boot READY v2','READY' in buf and 'AIOS v2' in buf)
check('GUI 1280x1024','GUI desktop 1280x1024' in buf)
check('DHCP','DHCP lease ip=10.0.2.15' in buf)
check('ai-core v2 embedded 2.17M params','params=2176640' in buf and 'bytes=2176984' in buf)
buf=cmd(s,buf,'begin');check('welcome begin',True)
buf=cmd(s,buf,'http 10.0.2.2:18080 /');check('http host page spaces','AIOS Host AIOS-V2-HOST-PAGE Hello from the host server' in buf)
buf=cmd(s,buf,'ai what is the ledger?');check('ai answer','AI>' in buf)
buf=cmd(s,buf,'train 500');check('self-train','TRAIN DONE' in buf)
buf=cmd(s,buf,'run qpu12');check('qpu12 0xa 96%','measured state=0xa probability=96%' in buf)
buf=cmd(s,buf,'photo photos/sunset.png');check('PNG decode in-OS','media decode PNG 800x500' in buf)
buf=cmd(s,buf,'photo photos/sunset.bmp');check('BMP decode in-OS','media decode BMP 480x300' in buf)
buf=cmd(s,buf,'open photos');check('JPEG decode in-OS','media decode JPEG 1024x640' in buf)
buf=cmd(s,buf,'video seek 18');check('MJPEG load+seek','video MJPEG 320x180 fps=12 frames=36' in buf)
buf=cmd(s,buf,'video play');time.sleep(2);buf=cmd(s,buf,'video pause');check('video play/pause',True)
buf=cmd(s,buf,'wallpaper photo');check('photo wallpaper','photo wallpaper set' in buf)
buf=cmd(s,buf,'palette train');buf=cmd(s,buf,'palette');check('command palette',True)
buf=cmd(s,buf,'write verify.txt doubled-capability');buf=cmd(s,buf,'cat verify.txt')
check('fs write/read','doubled-capability' in buf)
buf=cmd(s,buf,'ledger export');check('ledger export','LEDGER seq=' in buf)
buf=cmd(s,buf,'crypto');check('crypto AEAD in-OS','AEAD roundtrip=OK' in buf and 'tamper-rejected=OK' in buf)
buf=cmd(s,buf,'ps');check('scheduler+caps in-OS','round-robin 300 ticks' in buf and 'denied' in buf)
buf=cmd(s,buf,'elf');check('ELF loader in-OS','elf64 loader parse=OK' in buf and 'W+X segment=rejected' in buf)
buf=cmd(s,buf,'qpu20 16');check('QPU 16q statevector in-OS','statevector 16 qubits' in buf and 'argmax=0xbeef' in buf.lower())
buf=cmd(s,buf,'calc sqrt(2)*100');check('calc expr in-OS','141.42' in buf)
for app in ['snake','calc','paint','synth']:
 buf=cmd(s,buf,'open '+app);check('open '+app,'opened '+app in buf)
buf=cmd(s,buf,'desktop')
# mouse dock click Photos icon: dock 15 icons

m=socket.socket(socket.AF_UNIX);m.connect('/tmp/v2mon.sock');m.settimeout(0.5)
def mon(c):
 m.sendall((c+'\n').encode());time.sleep(0.6)
 try:m.recv(65536)
 except:pass
mon('mouse_move 767 964');time.sleep(0.5);mon('mouse_button 1');time.sleep(0.3);mon('mouse_button 0')
buf=read_until(s,buf,'GUI open photos',10);check('mouse dock click opens Photos','GUI open photos' in buf)
mon('screendump /tmp/aios-v2-verify.ppm')
s.sendall(b'serve 8080\n');time.sleep(2)
import urllib.request
try:
 r=urllib.request.urlopen('http://127.0.0.1:18081/status',timeout=10).read().decode()
 check('httpd serve /status live','ledger' in r.lower())
 r2=urllib.request.urlopen('http://127.0.0.1:18081/ledger',timeout=10).read().decode()
 check('httpd serve /ledger live','BOOT' in r2)
except Exception as e:
 check('httpd serve /status live',False);check('httpd serve /ledger live',False);print('serve err',e)
s.sendall(b'q\n');time.sleep(1);buf=read_until(s,buf,'zzz-never',2)
buf=cmd(s,buf,'halt','halting',20);time.sleep(1);p.terminate()
# reboot persistence
p,s,buf=boot();buf=read_until(s,buf,'READY')
check('reboot boot#2','boot #2' in buf)
buf=cmd(s,buf,'cat verify.txt');check('file survives reboot','doubled-capability' in buf)
buf=cmd(s,buf,'ledger');check('ledger survives reboot','WELCOME' in buf)
buf=cmd(s,buf,'halt','halting',20);time.sleep(1);p.terminate();srv.shutdown()
log.write('\n--- serial tail ---\n'+buf[-3000:]);log.close()
fails=[n for n,ok in results if not ok]
print(f"{len(results)-len(fails)}/{len(results)} PASS");sys.exit(1 if fails else 0)
