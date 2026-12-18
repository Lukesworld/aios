#!/usr/bin/env python3
import subprocess,os,time,select,socket,sys
Q=os.path.join(os.environ.get('AIOS_QEMU_ROOT', os.path.expanduser('~/workspace/tools/qemu-root')),'usr/bin/qemu-system-x86_64')
env=dict(os.environ); r=os.environ.get('AIOS_QEMU_ROOT', os.path.expanduser('~/workspace/tools/qemu-root')); env['LD_LIBRARY_PATH']=r+'/usr/lib/x86_64-linux-gnu:'+r+'/lib/x86_64-linux-gnu'; env['QEMU_MODULE_DIR']=r+'/usr/lib/x86_64-linux-gnu/qemu'
root=os.environ.get('AIOS_QEMU_ROOT', os.path.expanduser('~/workspace/tools/qemu-root'))
mon='/tmp/aios-mon.sock'
try: os.unlink(mon)
except: pass
p=subprocess.Popen([Q,'-m','128','-cdrom',os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),'build','aios-v0.iso'),
 '-nic','none','-serial','stdio','-display','none','-monitor',f'unix:{mon},server,nowait',
 '-L',root+'/usr/share/qemu','-L',root+'/usr/share/seabios'],
 stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,env=env)
out=b''
def drain(sec):
    global out; end=time.time()+sec
    while time.time()<end:
        r,_,_=select.select([p.stdout],[],[],0.2)
        if r:
            d=os.read(p.stdout.fileno(),4096)
            if not d: break
            out+=d
drain(4)
for cmd in [b'help\n',b'run qpu12\n',b'run vm\n',b'ai hello from verify\n',b'ledger export\n',b'mem\n']:
    p.stdin.write(cmd); p.stdin.flush(); drain(1.2)
# screenshot via monitor
try:
    s=socket.socket(socket.AF_UNIX); s.connect(mon); time.sleep(0.3)
    s.sendall(b'screendump /tmp/aios-screen.ppm\n'); time.sleep(1); s.close()
except Exception as e: print('screendump error',e)
p.stdin.write(b'halt\n'); p.stdin.flush(); drain(1)
p.terminate()
txt=out.decode(errors='replace')
open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),'build','boot-log.txt'),'w').write(txt)
print(txt)
print('---CHECKS---')
for k in ['AIOS v0 BOOT','READY','GUI desktop 800x600','measured state=0xa','6*7+10 = 52','LEDGER seq=','AI-CORE>']:
    print(k, 'PASS' if k in txt else 'FAIL')
print('screenshot bytes', os.path.getsize('/tmp/aios-screen.ppm') if os.path.exists('/tmp/aios-screen.ppm') else 0)
