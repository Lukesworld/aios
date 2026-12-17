import fs from 'fs'; import zlib from 'zlib'; import crypto from 'crypto';
const H=process.env.HOME;
const wasm=fs.readFileSync(H+'/workspace/aios-site/maximize-track/vcomputer-max.wasm');
const guest=fs.readFileSync(H+'/workspace/aios-site/guest.img');
const disk=fs.readFileSync(H+'/workspace/aios-site/state.img');
async function boot(){
 const {instance}=await WebAssembly.instantiate(wasm,{});
 const ex=instance.exports, mem=()=>new Uint8Array(ex.memory.buffer);
 ex.vc_init(800,600);
 mem().set(disk.subarray(0,ex.vc_disk_cap()),ex.vc_disk_ptr()); ex.vc_set_disk_len(disk.length);
 mem().set(guest,ex.vc_ram_ptr()+0x7c00);
 return {ex,mem};
}
const t0=performance.now(); const {ex,mem}=await boot(); const tInst=performance.now()-t0;
console.log('instantiate+load ms',tInst.toFixed(2),'linearMem MiB',(ex.memory.buffer.byteLength/1048576).toFixed(1),'ram MiB',ex.vc_ram_size()/1048576);
for(const slice of [100000,300000,1000000,3000000]){
 const a=performance.now(); ex.vc_run(slice); const dt=performance.now()-a;
 console.log(`slice ${slice} insns ${dt.toFixed(2)}ms ${(slice/dt/1000).toFixed(1)} MIPS serialLen=${ex.vc_serial_len()}`);
}
// checkpoint = full linear memory sparse pages
const m=mem(); const pages=[]; let nz=0;
for(let p=0;p<m.length;p+=65536){let any=false;for(let i=p;i<p+65536;i++)if(m[i]){any=true;break} if(any){nz++;pages.push(m.subarray(p,p+65536))}}
const sparse=Buffer.concat(pages.map(p=>Buffer.from(p)));
const gz=zlib.gzipSync(sparse,{level:9});
console.log('checkpoint nonzeroPages',nz,'sparse KiB',(sparse.length/1024).toFixed(0),'gzip KiB',(gz.length/1024).toFixed(0));
// restore into fresh instance and continue
const b=await boot(); const bm=b.mem();
// NOTE: page indices lost in this quick sparse concat; measure full-memory gzip instead
const fullGz=zlib.gzipSync(Buffer.from(m),{level:9});
console.log('full linear gzip KiB',(fullGz.length/1024).toFixed(0));
const c0=performance.now(); const raw=zlib.gunzipSync(fullGz); bm.set(raw); const cdt=performance.now()-c0;
const before=b.ex.vc_insns_lo(); b.ex.vc_run(300000);
console.log('restore gunzip+copy ms',cdt.toFixed(2),'insns advanced',b.ex.vc_insns_lo()-before,'serialLen',b.ex.vc_serial_len());
// deterministic shard bench (primes) sized for 10ms
function primes(lo,hi){let c=0;for(let n=lo;n<hi;n++){let p=n>=2;for(let d=2;d*d<=n;d++)if(n%d===0){p=false;break} if(p)c++}return c}
for(const hi of [20000,50000,100000]){const a=performance.now();const c=primes(0,hi);console.log(`primes<${hi}=${c} ${(performance.now()-a).toFixed(2)}ms`)}
// hashchain via subtle (async, CPU-light per iter?)
let h=await crypto.subtle.digest('SHA-256',new TextEncoder().encode('aios'));
const a=performance.now(); for(let i=0;i<2000;i++) h=await crypto.subtle.digest('SHA-256',h);
console.log('hashchain 2000 iter ms',(performance.now()-a).toFixed(2));
