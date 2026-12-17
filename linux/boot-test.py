import subprocess,os,time,select,sys
env=dict(os.environ,QEMU_MODULE_DIR=os.path.expanduser('~/workspace/tools/qemu-root/usr/lib/x86_64-linux-gnu/qemu'),LD_LIBRARY_PATH=os.path.expanduser('~/workspace/tools/qemu-root/usr/lib/x86_64-linux-gnu')+':'+os.path.expanduser('~/workspace/tools/qemu-root/lib/x86_64-linux-gnu'))
q=os.path.expanduser('~/workspace/tools/qemu-root/usr/bin/qemu-system-x86_64')
cmd=[q,'-L',os.path.expanduser('~/workspace/tools/qemu-root/usr/share/qemu'),'-L',os.path.expanduser('~/workspace/tools/qemu-root/usr/share/seabios'),'-m','512','-cdrom','aios-linux.iso','-device','virtio-vga,romfile=','-netdev','user,id=n0,hostfwd=tcp::18080-:8080','-device','virtio-net-pci,netdev=n0,romfile=','-nographic','-serial','stdio','-monitor','none','-no-reboot']
t0=time.time(); p=subprocess.Popen(cmd,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,env=env)
out=b''; sent=False
while time.time()-t0<90:
    r,_,_=select.select([p.stdout],[],[],1)
    if r:
        d=os.read(p.stdout.fileno(),65536)
        if not d: break
        out+=d
        if b'AIOS_READY' in out and not sent:
            print(f'READY after {time.time()-t0:.1f}s'); sent=True
            time.sleep(1)
            p.stdin.write(b"uname -a; echo ---GPU---; ls /dev/dri /dev/fb0 2>&1; cat /sys/class/graphics/fb0/name 2>/dev/null; lsmod | head; echo ---NET---; ip addr show eth0; wget -qO- http://127.0.0.1:8080/; echo ---AI---; echo /explain | timeout 30 ai /usr/share/aios/weights_int8.bin; echo ---LEDGER---; ledger verify; echo AIOS_TEST_''DONE\n"); p.stdin.flush()
        if b'AIOS_TEST_DONE' in out: break
p.kill()
txt=out.decode(errors='replace')
open('boot-log.txt','w').write(txt)
print(txt[-4000:])
