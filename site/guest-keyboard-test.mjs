import fs from 'fs';import assert from 'node:assert';
import {createRequire} from 'module';const req=createRequire(import.meta.url);
const AIOSWasm=req('./vcomputer-wasm.js');
const guest=fs.readFileSync(new URL('./guest.img',import.meta.url));
const state=fs.readFileSync(new URL('./state.img',import.meta.url));
const m=await AIOSWasm.createMachine(fs.readFileSync(new URL('./vcomputer.wasm',import.meta.url)),
 {disk:new Uint8Array(state),vesaMax:[800,600]});
m.load(0x7c00,new Uint8Array(guest));
const run=(n=12)=>{for(let i=0;i<n;i++)m.run(20000000);};
for(let i=0;i<60&&!m.serialOut.includes('READY');i++)m.run(20000000);
assert(m.serialOut.includes('READY'),'boot READY');
async function cmd(c){const b=m.serialOut.length;m.pushSerial(c+'\r');
 for(let i=0;i<80;i++){m.run(20000000);const s=m.serialOut.slice(b);
  if(s.includes('\nOK')&&s.lastIndexOf('AIOS>')>s.indexOf('\nOK'))break;}
 return m.serialOut.slice(b);}
let out=await cmd('begin');console.log(out.trim().split('\n').at(-2));
out=await cmd('keyboard status');console.log(out);
let g=out.match(/guest keyboard open=1 x=(\d+) y=(\d+) w=(\d+) h=(\d+) focus=(\w+)/);
assert(g,'guest keyboard status');let [x,y,w,h]=g.slice(1,5).map(Number);
console.log('geom',x,y,w,h,'focus',g[5]);
// mouse bridge (same packets domain sends): first packet discarded by guest
let gx=400,gy=300,btn=0,primed=false;
function packet(dx,dy,b){if(!primed){m.pushMouse([8,0,0]);primed=true;}
 while(dx||dy||b!==undefined){const cx=Math.max(-127,Math.min(127,dx)),cy=Math.max(-127,Math.min(127,dy));
  let f=8|(b&3);if(cx<0)f|=0x10;if(cy>0)f|=0x20;
  m.pushMouse([f,cx&255,(-cy)&255]);dx-=cx;dy-=cy;if(b!==undefined)b=undefined;}}
function move(nx,ny){packet(nx-gx,ny-gy,btn);gx=nx;gy=ny;run(3);}
function press(nx,ny){move(nx,ny);btn=1;packet(0,0,btn);run(4);}
function release(){btn=0;packet(0,0,btn);run(4);}
function click(nx,ny){press(nx,ny);release();}
const cell=(w-20)/15,rowH=(h-58)/5;
const keyXY=(row,unitsBefore,units=1)=>[Math.round(x+10+cell*unitsBefore+(cell*units-5)/2),
                                      Math.round(y+48+row*rowH+(rowH-5)/2)];
// type "help" + Enter entirely by clicking guest keys (focus=Terminal)
const before=m.serialOut.length;
for(const [r,u,units] of [[2,7],[1,4],[2,10],[1,11],[2,13,2]]){const [kx,ky]=keyXY(r,u,units);click(kx,ky);}
run(20);out=m.serialOut.slice(before);console.log('typed-help output:',out.slice(0,300));
assert(out.includes('commands:'),'guest keys reached focused Terminal (help executed)');
// drag title freely: -120,-90
press(x+300,y+22);move(x+180,y-68);release();run(30);
out=await cmd('keyboard status');console.log(out);
let g2=out.match(/x=(\d+) y=(\d+) w=(\d+) h=(\d+)/);assert(g2);
let [x2,y2,w2,h2]=g2.slice(1).map(Number);
assert(x2===0&&Math.abs(y2-(y-90))<=2,`drag moved ${x},${y} -> ${x2},${y2} (x clamped at screen edge)`);
// resize via corner grip: -110,-40
press(x2+w2-20,y2+h2-20);move(x2+w2-130,y2+h2-60);release();run(30);
out=await cmd('keyboard status');console.log(out);
let g3=out.match(/x=(\d+) y=(\d+) w=(\d+) h=(\d+)/);let [x3,y3,w3,h3]=g3.slice(1).map(Number);
assert(Math.abs(w3-(w2-110))<=3&&Math.abs(h3-(h2-40))<=3,`resize ${w2}x${h2} -> ${w3}x${h3}`);
// focused Editor receives guest keys: open editor, click x y keys, save, read back
out=await cmd('open editor');assert(out.includes('opened editor'));
const cell3=(w3-20)/15,rowH3=(h3-58)/5;
const k3=(row,u)=>[Math.round(x3+10+cell3*u+(cell3-5)/2),Math.round(y3+48+row*rowH3+(rowH3-5)/2)];
for(const [r,u] of [[3,3],[1,7]]){const [kx,ky]=k3(r,u);click(kx,ky);} // x, y
run(10);
out=await cmd('save');out=await cmd('cat editor.txt');console.log('editor.txt:',out);
assert(/xy/.test(out),'guest keys reached focused Editor');
// framebuffer proof + screenshot
run(10);const fb=m.getFramebuffer();let nz=0;
for(let i=0;i<fb.data.length;i+=4)if(fb.data[i]||fb.data[i+1]||fb.data[i+2])nz++;
console.log('fb',fb.width,fb.height,'nonzero',nz);assert(nz>100000);
let ppm=Buffer.from(`P6\n${fb.width} ${fb.height}\n255\n`);let rgb=Buffer.alloc(fb.width*fb.height*3);
for(let i=0,j=0;i<fb.data.length;i+=4,j+=3){rgb[j]=fb.data[i+2];rgb[j+1]=fb.data[i+1];rgb[j+2]=fb.data[i];}
fs.writeFileSync(new URL('./guest-keyboard.ppm',import.meta.url),Buffer.concat([ppm,rgb]));
console.log('GUEST KEYBOARD PASS boot/type-terminal/drag/resize/type-editor');
