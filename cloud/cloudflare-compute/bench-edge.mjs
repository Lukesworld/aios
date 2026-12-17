import fs from 'fs'; import zlib from 'zlib';
const H=process.env.HOME, D=H+'/workspace/aios-cloud/cloudflare-compute/';
const wasm=fs.readFileSync(D+'vcomputer-edge.wasm');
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
const t0=performance.now(); const {ex,mem}=await boot();
console.log('linearMiB',ex.memory.buffer.byteLength/1048576,'instantiateMs',(performance.now()-t0).toFixed(1));
let total=0; const start=performance.now();
while(total<400_000_000){
 ex.vc_run(10_000_000); total+=10_000_000;
 const s=new TextDecoder('latin1').decode(mem().subarray(ex.vc_serial_ptr(),ex.vc_serial_ptr()+ex.vc_serial_len()));
 if(s.includes('READY')){console.log('READY insns',total,'ms',(performance.now()-start).toFixed(0),'MIPS',(total/(performance.now()-start)/1000).toFixed(1));break}
}
// framebuffer nonzero
const fb=mem().subarray(ex.vc_fb_ptr(),ex.vc_fb_ptr()+800*600*4); let nz=0; for(let i=0;i<fb.length;i+=4) if(fb[i]|fb[i+1]|fb[i+2]) nz++;
console.log('fb nonzero px',nz,'/',800*600);
// checkpoint sparse pages with indices
const m=mem(), idx=[], chunks=[];
for(let p=0;p<m.length;p+=65536){let any=false;for(let i=p;i<p+65536;i++)if(m[i]){any=true;break} if(any){idx.push(p/65536);chunks.push(Buffer.from(m.subarray(p,p+65536)))}}
const sparse=Buffer.concat(chunks), gz=zlib.gzipSync(sparse,{level:6});
console.log('ckpt pages',idx.length,'sparseKiB',(sparse.length/1024).toFixed(0),'gzipKiB',(gz.length/1024).toFixed(0));
// restore fresh + continue deterministically twice
async function restore(){
 const b=await boot(), bm=b.mem(); bm.fill(0);
 const raw=zlib.gunzipSync(gz);
 idx.forEach((pg,i)=>bm.set(raw.subarray(i*65536,(i+1)*65536),pg*65536));
 return b;
}
const r0=performance.now(); const r1=await restore(); console.log('restoreMs',(performance.now()-r0).toFixed(1));
r1.ex.vc_run(5_000_000);
const h1=Buffer.from(r1.mem().subarray(r1.ex.vc_fb_ptr(),r1.ex.vc_fb_ptr()+800*600*4));
const r2=await restore(); r2.ex.vc_run(5_000_000);
const h2=Buffer.from(r2.mem().subarray(r2.ex.vc_fb_ptr(),r2.ex.vc_fb_ptr()+800*600*4));
console.log('deterministic restore fb equal',h1.equals(h2),'insns',r1.ex.vc_insns_lo());
console.log('serial tail:',new TextDecoder('latin1').decode(mem().subarray(ex.vc_serial_ptr(),ex.vc_serial_ptr()+ex.vc_serial_len())).slice(-300));
