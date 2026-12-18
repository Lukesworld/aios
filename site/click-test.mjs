import {readFileSync,writeFileSync} from 'node:fs';import {createRequire} from 'node:module';
const require=createRequire(import.meta.url);
const guest=readFileSync(process.argv[2]);const state=readFileSync(process.argv[3]);
const pkt=(dx,dy,btn=0)=>{let b=8|btn;if(dx<0)b|=0x10;if(dy>0)b|=0x20;return [b,dx&255,(-dy)&255];};
function shot(m,name){const fb=m.getFramebuffer(),rgb=Buffer.alloc(fb.width*fb.height*3);
 for(let i=0;i<fb.width*fb.height;i++){rgb[i*3]=fb.data[i*4+2];rgb[i*3+1]=fb.data[i*4+1];rgb[i*3+2]=fb.data[i*4];}
 writeFileSync(new URL('./'+name,import.meta.url),Buffer.concat([Buffer.from(`P6\n${fb.width} ${fb.height}\n255\n`),rgb]));}
const {createMachine}=require('./vcomputer-wasm.js');
const m=await createMachine(readFileSync(new URL('./vcomputer.wasm',import.meta.url)),{disk:new Uint8Array(state),vesaMax:[800,600]});
m.load(0x7c00,guest);const t0=Date.now();
while(!m.serialOut.includes('READY')&&Date.now()-t0<180000)m.run(5000000);
console.log('READY',m.serialOut.includes('READY'),'insns',m.insns,'ms',Date.now()-t0);
console.log(m.serialOut.slice(-400));
shot(m,'click-before.ppm');
let cx=400,cy=300;m.pushMouse([8,0,0]);m.run(2000000);
function moveTo(x,y){while(cx!==x||cy!==y){const dx=Math.max(-100,Math.min(100,x-cx)),dy=Math.max(-100,Math.min(100,y-cy));
 m.pushMouse(pkt(dx,dy));cx+=dx;cy+=dy;m.run(2000000);} }
function click(){m.pushMouse(pkt(0,0,1));m.run(3000000);m.pushMouse(pkt(0,0,0));m.run(30000000);}
const t1=m.insns;moveTo(410,310);m.run(5000000);console.log('move repaint insns',m.insns-t1);
click();console.log('after welcome click serial:',JSON.stringify(m.serialOut.slice(-200)));shot(m,'click-welcome.ppm');
// Files is dock index 3: cx=200, cy=542
moveTo(200,542);click();
console.log('after Files click serial:',JSON.stringify(m.serialOut.slice(-300)));
m.run(60000000);shot(m,'click-files.ppm');
console.log('mouse debug',m.exports?{q:m.exports.vc_mouse_q(),irq12:m.exports.vc_irq12_count(),fail:m.exports.vc_irq12_fail(),masks:m.exports.vc_pic_masks().toString(16)}:{});console.log('GUI open Files?',m.serialOut.includes('GUI open Files'),'total insns',m.insns);
m.pushSerial('mouse\r');m.run(100000000);console.log('serial mouse:',JSON.stringify(m.serialOut.slice(-200)));
