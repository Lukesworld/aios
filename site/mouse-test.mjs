import {readFileSync,writeFileSync} from 'node:fs';import {createRequire} from 'node:module';
const require=createRequire(import.meta.url);
const guest=readFileSync(new URL('./guest.img',import.meta.url));
const state=readFileSync(new URL('./state.img',import.meta.url));
const pkt=(dx,dy,btn=0)=>{let b=8|btn;if(dx<0)b|=0x10;if(dy>0)b|=0x20;return [b,dx&255,(-dy)&255];};
function shot(m,name){const fb=m.getFramebuffer(),rgb=Buffer.alloc(fb.width*fb.height*3);
 for(let i=0;i<fb.width*fb.height;i++){rgb[i*3]=fb.data[i*4+2];rgb[i*3+1]=fb.data[i*4+1];rgb[i*3+2]=fb.data[i*4];}
 writeFileSync(new URL('./'+name,import.meta.url),Buffer.concat([Buffer.from(`P6\n${fb.width} ${fb.height}\n255\n`),rgb]));}
async function drive(m,label){
 m.load(0x7c00,guest);const t0=Date.now();
 while(!m.serialOut.includes('READY')&&Date.now()-t0<180000)m.run(5000000);
 console.log(label,'READY',m.serialOut.includes('READY'),'insns',m.insns);
 shot(m,'mouse-before-'+label+'.ppm');
 m.pushMouse([8,0,0]);
 for(let i=0;i<10;i++){m.pushMouse(pkt(-20,-15));m.run(300000);} // guest dx-200, dy-150 => (200,150) from (400,300)
 m.run(250000000);shot(m,'mouse-after-'+label+'.ppm');console.log(label,'debug',m.exports?{q:m.exports.vc_mouse_q(),irq12:m.exports.vc_irq12_count(),fail:m.exports.vc_irq12_fail(),masks:m.exports.vc_pic_masks().toString(16)}:{q:m.mouseData,masks:m.picMask});
 m.pushSerial('mouse\r');m.run(30000000);
 console.log(label,'serial tail',JSON.stringify(m.serialOut.slice(-250)));
}
const {createMachine}=require('./vcomputer-wasm.js');
await drive(await createMachine(readFileSync(new URL('./vcomputer.wasm',import.meta.url)),{disk:state,vesaMax:[800,600]}),'WASM');
const J=require('./vcomputer.js');const Machine=J.Machine||J;
await drive(new Machine({disk:new Uint8Array(state),vesaMax:[800,600]}),'JS');
