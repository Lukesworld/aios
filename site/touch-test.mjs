// Touch-direct + Agent API proof: serve site locally, boot, tap Files dock icon
// at absolute guest coords via synthetic touch, assert serial "GUI open Files".
import puppeteer from '/tmp/touchtest/node_modules/puppeteer-core/lib/puppeteer/puppeteer-core.js';
import {createServer} from 'node:http';import {readFile} from 'node:fs/promises';
import {extname,join} from 'node:path';
const root=new URL('.',import.meta.url).pathname;
const types={'.html':'text/html','.js':'text/javascript','.wasm':'application/wasm','.webp':'image/webp','.png':'image/png','.webmanifest':'application/manifest+json','.jpg':'image/jpeg'};
const srv=createServer(async(req,res)=>{let p=req.url.split('?')[0];if(p==='/')p='/index.html';
 try{const b=await readFile(join(root,p));res.writeHead(200,{'Content-Type':types[extname(p)]||'application/octet-stream','Cross-Origin-Opener-Policy':'same-origin','Cross-Origin-Embedder-Policy':'require-corp','Cross-Origin-Resource-Policy':'same-origin'});res.end(b);}
 catch{res.writeHead(404);res.end();}});
await new Promise(r=>srv.listen(18799,r));
const browser=await puppeteer.launch({executablePath:process.env.HOME+'/.cache/puppeteer/chrome/linux-160.0.8195.19/chrome-linux64/chrome',headless:true,args:['--no-sandbox']});
const page=await browser.newPage();
await page.setViewport({width:412,height:915,isMobile:true,hasTouch:true});
page.on('console',m=>console.log('PAGE',m.text().slice(0,160)));
await page.goto('http://127.0.0.1:18799/',{waitUntil:'domcontentloaded'});
const mode0=await page.evaluate(()=>({mode:AIOSAgent.status().mode,touchOn:document.getElementById('modeTouch').classList.contains('on'),api:Object.keys(AIOSAgent)}));
console.log('initial',JSON.stringify(mode0));
await page.evaluate(()=>{document.getElementById('modePad').click();});
console.log('after trackpad toggle',await page.evaluate(()=>AIOSAgent.status().mode));
await page.evaluate(()=>{document.getElementById('modeTouch').click();});
console.log('after touch toggle',await page.evaluate(()=>AIOSAgent.status().mode));
await page.evaluate(()=>{AIOSAgent.boot();});
await new Promise(r=>setTimeout(r,2000));
console.log('status text',await page.evaluate(()=>document.getElementById('status').textContent));
// wait GUI live / READY-ish: poll status insns
for(let i=0;i<45;i++){await new Promise(r=>setTimeout(r,2000));
 const st=await page.evaluate(()=>AIOSAgent.status());console.log('poll',JSON.stringify(st));
 if(st.guiLive&&st.insns>170000000)break;}
await new Promise(r=>setTimeout(r,3000));
// synthetic touch tap: welcome dismiss (centre), then Files dock (guest 200,542)
async function tapGuest(gx,gy){
 const pt=await page.evaluate(([gx,gy])=>{const c=document.getElementById('screen'),r=c.getBoundingClientRect();
  const sc=Math.min(r.width/c.width,r.height/c.height);
  return {x:r.left+(r.width-c.width*sc)/2+gx*sc,y:r.top+(r.height-c.height*sc)/2+gy*sc};},[gx,gy]);
 console.log('tap guest',gx,gy,'-> css',JSON.stringify(pt));
 await page.touchscreen.touchStart(pt.x,pt.y);
 await new Promise(r=>setTimeout(r,120));
 await page.touchscreen.touchEnd();
 await new Promise(r=>setTimeout(r,4000));
 console.log('cursor after tap',await page.evaluate(()=>AIOSAgent.status().cursor));
}
await tapGuest(400,310);
await tapGuest(200,542);
await new Promise(r=>setTimeout(r,6000));
const term=await page.evaluate(()=>document.getElementById('term').textContent.slice(-500));
console.log('serial tail:',JSON.stringify(term));
console.log('GUI open Files?',term.includes('GUI open Files'));
await page.screenshot({path:new URL('./touch-files.png',import.meta.url).pathname});
await browser.close();srv.close();
process.exit(term.includes('GUI open Files')?0:1);
