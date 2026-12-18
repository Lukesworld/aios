/* Steroids bench: boot MIPS, serial input latency, framebuffer conversion. */
import {readFileSync} from 'node:fs';import {createRequire} from 'node:module';
const require=createRequire(import.meta.url);const {createMachine}=require('./vcomputer-wasm.js');
const wasm=readFileSync(new URL('./vcomputer.wasm',import.meta.url));
const guest=readFileSync(new URL('./guest.img',import.meta.url));
const state=readFileSync(new URL('./state.img',import.meta.url));
const m=await createMachine(wasm,{disk:state,vesaMax:[800,600]});m.load(0x7c00,guest);
let t0=performance.now();while(!m.serialOut.includes('READY')&&m.insns<600e6)m.run(5e6);
let dt=(performance.now()-t0)/1000;console.log(`boot insns=${m.insns} time=${dt.toFixed(3)}s MIPS=${(m.insns/dt/1e6).toFixed(2)} ramMiB=${m.exports.vc_ram_size()/1048576} READY=${m.serialOut.includes('READY')}`);
const before=m.serialOut.length;t0=performance.now();m.pushSerial('metrics\r');
while(!m.serialOut.slice(before).includes('AIOS>')&&performance.now()-t0<5000)m.run(2e6);
console.log(`input metrics latencyMs=${(performance.now()-t0).toFixed(1)} out=${JSON.stringify(m.serialOut.slice(before,before+160))}`);
const fb=m.getFramebuffer();t0=performance.now();let nz=0;for(let i=0;i<fb.data.length;i+=4)if(fb.data[i]|fb.data[i+1]|fb.data[i+2])nz++;
console.log(`frame ${fb.width}x${fb.height} nonzeroPx=${nz} scanMs=${(performance.now()-t0).toFixed(2)}`);
