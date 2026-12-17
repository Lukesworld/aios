import fs from 'fs';import assert from 'node:assert';
import {createRequire} from 'module';const req=createRequire(import.meta.url);
const AIOSWasm=req('./vcomputer-wasm.js');
const m=await AIOSWasm.createMachine(fs.readFileSync('./vcomputer.wasm'),
 {disk:new Uint8Array(fs.readFileSync('./state.img')),vesaMax:[800,600]});
m.load(0x7c00,new Uint8Array(fs.readFileSync('./guest.img')));
for(let i=0;i<80&&!m.serialOut.includes('READY');i++)m.run(20000000);
assert(m.serialOut.includes('READY'),'READY');
async function cmd(c){const b=m.serialOut.length;m.pushSerial(c+'\r');
 for(let i=0;i<100;i++){m.run(20000000);const s=m.serialOut.slice(b);
  if(s.includes('\nOK')||s.includes('REFUSED'))break;}
 const out=m.serialOut.slice(b);console.log('>',c,'\n'+out.trim());return out;}
await cmd('begin');
assert((await cmd('metrics')).includes('guest-measured'));
assert((await cmd('agents')).includes('subordinate'));
assert((await cmd('arch')).includes('RENDERER ON DOMAIN'));
assert((await cmd('power')).includes('zero-spend'));
assert((await cmd('colab boot os')).includes('REFUSED consent'));
assert((await cmd('colab login')).includes('ONE Google login'));
assert((await cmd('colab boot os --consent')).includes('job-'));
assert((await cmd('colab monitor 42')).includes('step=42'));
assert((await cmd('colab import os')).includes('staged=1'));
assert((await cmd('colab status')).includes('STAGED'));
assert((await cmd('route keyboard')).includes('GUEST'));
const fb=m.getFramebuffer();let nz=0;
for(let i=0;i<fb.data.length;i+=4)if(fb.data[i]||fb.data[i+1]||fb.data[i+2])nz++;
console.log('fb',fb.width,fb.height,'nonzero',nz);assert(nz>100000);
console.log('GUEST TERMINAL PASS metrics/agents/arch/power/colab inside AIOS');
