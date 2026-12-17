import fs from 'fs';
const {createRequire}=await import('module'); const req=createRequire(import.meta.url);
const AIOSWasm=req('./vcomputer-wasm.js');
const guest=fs.readFileSync(new URL('./guest.img',import.meta.url));
let state=fs.readFileSync(new URL('./state.img',import.meta.url));
async function boot(disk){
 const m=await AIOSWasm.createMachine(fs.readFileSync(new URL('./vcomputer.wasm',import.meta.url)),{disk:new Uint8Array(disk),vesaMax:[800,600]});
 m.load(0x7c00,new Uint8Array(guest));
 for(let i=0;i<60&&!m.serialOut.includes('READY');i++)m.run(20000000);
 return m;}
async function cmd(m,c){const before=m.serialOut.length;const t0=Date.now();
 m.pushSerial(c+'\r');
 for(let i=0;i<60;i++){m.run(20000000);const s=m.serialOut.slice(before);if(s.includes('\nOK')&&s.lastIndexOf('AIOS>')>s.indexOf('\nOK'))break;}
 const out=m.serialOut.slice(before);console.log(`$ ${c}  [${Date.now()-t0}ms insns=${m.insns}]\n${out}`);return out;}
let m=await boot(state);
console.log(m.serialOut.split('\n').filter(l=>/ai-core|READY|state disk|DHCP|params/.test(l)).join('\n'));
let fails=[];
const check=(n,ok)=>{console.log((ok?'PASS ':'FAIL ')+n);if(!ok)fails.push(n);};
check('insns positive',m.insns>0);
let o=await cmd(m,'cat README.txt');check('cat README content',o.includes('AIOS filesystem'));
o=await cmd(m,'write documents/probe.txt hello-aios-123');check('write ok',o.includes('bytes=14'));
o=await cmd(m,'cat documents/probe.txt');check('cat probe readback',o.includes('hello-aios-123'));
o=await cmd(m,'ledger');check('ledger hashes nonzero',/hash=[0-9a-f]{16}/.test(o)&&!/hash=0000000000000000/.test(o));
check('ledger prev chained',o.includes('prev=')&&!/prev=0000000000000000\.\. hash=0000/.test(o));
o=await cmd(m,'mem');check('mem frames/heap nonzero',/frames used=[1-9]/.test(o)&&/heap used=[1-9]/.test(o));
o=await cmd(m,'ai hello');check('ai not degenerate ssss',!/ssssssss/.test(o));
o=await cmd(m,'help');check('help ok',o.includes('commands:'));
const fb=m.getFramebuffer();let nz=0;for(let i=0;i<fb.data.length;i+=4)if(fb.data[i]||fb.data[i+1]||fb.data[i+2])nz++;
console.log('fb',fb.width,fb.height,'nonzero px',nz);check('fb nonblank',nz>100000);
// screenshot PPM
let ppm=Buffer.from(`P6\n${fb.width} ${fb.height}\n255\n`);let rgb=Buffer.alloc(fb.width*fb.height*3);
for(let i=0,j=0;i<fb.data.length;i+=4,j+=3){rgb[j]=fb.data[i+2];rgb[j+1]=fb.data[i+1];rgb[j+2]=fb.data[i];}
fs.writeFileSync(new URL('./defect-fix.ppm',import.meta.url),Buffer.concat([ppm,rgb]));
// reboot with persisted disk
const disk2=m.disk;console.log('disk bytes',disk2.length);
let m2=await boot(disk2);
o=await cmd(m2,'cat documents/probe.txt');check('persistence across reboot',o.includes('hello-aios-123'));
o=await cmd(m2,'ledger');check('ledger persisted nonzero',/hash=[0-9a-f]{16}/.test(o)&&!/hash=0000000000000000/.test(o));
console.log(fails.length?'FAILURES: '+fails.join(', '):'ALL PASS');
process.exit(fails.length?1:0);
