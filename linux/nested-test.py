import subprocess,os,time,select
env=dict(os.environ,QEMU_MODULE_DIR=os.path.expanduser('~/workspace/tools/qemu-root/usr/lib/x86_64-linux-gnu/qemu'),LD_LIBRARY_PATH=os.path.expanduser('~/workspace/tools/qemu-root/usr/lib/x86_64-linux-gnu')+':'+os.path.expanduser('~/workspace/tools/qemu-root/lib/x86_64-linux-gnu'))
q=os.path.expanduser('~/workspace/tools/qemu-root/usr/bin/qemu-system-x86_64')
cmd=[q,'-L',os.path.expanduser('~/workspace/tools/qemu-root/usr/share/qemu'),'-L',os.path.expanduser('~/workspace/tools/qemu-root/usr/share/seabios'),'-m','512','-cdrom','aios-linux.iso','-device','virtio-vga,romfile=','-netdev','user,id=n0','-device','virtio-net-pci,netdev=n0,romfile=','-nographic','-serial','stdio','-monitor','none','-no-reboot']
t0=time.time();p=subprocess.Popen(cmd,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,env=env)
out=b'';sent=False
while time.time()-t0<240:
 r,_,_=select.select([p.stdout],[],[],1)
 if r:
  d=os.read(p.stdout.fileno(),65536)
  if not d:break
  out+=d
  if b'AIOS_READY' in out and not sent:
   print(f'outer READY {time.time()-t0:.1f}s');sent=True;time.sleep(1)
   p.stdin.write(b"ls -lh /bin/vcomputer /usr/share/aios/vcomputer/; vcomputer-nested; echo NESTED_TEST_DONE rc=$?\n");p.stdin.flush()
  if b'NESTED_TEST_DONE' in out:break
p.kill();txt=out.decode(errors='replace');open('nested-boot-log.txt','w').write(txt);print(txt[-5000:])
