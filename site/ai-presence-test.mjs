import puppeteer from '/tmp/touchtest/node_modules/puppeteer-core/lib/puppeteer/puppeteer-core.js';
import {createServer} from 'node:http';import {readFile} from 'node:fs/promises';
import {extname,join} from 'node:path';
const root=new URL('.',import.meta.url).pathname;
const types={'.html':'text/html','.js':'text/javascript','.wasm':'application/wasm','.webp':'image/webp','.png':'image/png','.webmanifest':'application/manifest+json','.jpg':'image/jpeg'};
const srv=createServer(async(req,res)=>{let p=req.url.split('?')[0];if(p==='/')p='/index.html';
 try{const b=await readFile(join(root,p));res.writeHead(200,{'Content-Type':types[extname(p)]||'application/octet-stream','Cross-Origin-Opener-Policy':'same-origin','Cross-Origin-Embedder-Policy':'require-corp','Cross-Origin-Resource-Policy':'same-origin'});res.end(b);}
 catch{res.writeHead(404);res.end();}});
await new Promise(r=>srv.listen(18801,r));
const browser=await puppeteer.launch({executablePath:process.env.HOME+'/.cache/puppeteer/chrome/linux-160.0.8195.19/chrome-linux64/chrome',headless:true,args:['--no-sandbox','--use-fake-ui-for-media-stream','--use-fake-device-for-media-stream']});
const page=await browser.newPage();
await page.setViewport({width:1000,height:1400});
page.on('pageerror',e=>console.log('PAGEERROR',e.message));
await page.goto('http://127.0.0.1:18801/',{waitUntil:'domcontentloaded'});
await new Promise(r=>setTimeout(r,1500));
console.log('presence',await page.evaluate(()=>AIOSPresence.status()));
await page.click('#bootBtn');
for(let i=0;i<45;i++){await new Promise(r=>setTimeout(r,2000));
 const st=await page.evaluate(()=>AIOSAgent.status());console.log('poll',JSON.stringify(st));
 if(st.guiLive&&st.insns>165000000)break;}
await page.evaluate(()=>document.getElementById('aiAvatar').click());
await new Promise(r=>setTimeout(r,6000)); // let decision engine tick while live
await page.type('#aiText','status');
await page.click('#aiSend');
await new Promise(r=>setTimeout(r,800));
const out=await page.evaluate(()=>({presence:AIOSPresence.status(),
 panelHidden:document.getElementById('aiPanel').hidden,
 now:document.getElementById('aiNow').textContent,
 feed:[...document.querySelectorAll('#aiFeed li')].slice(0,5).map(li=>li.textContent.trim()),
 tasks:[...document.querySelectorAll('#aiTasks li')].map(li=>li.textContent.trim()),
 reply:document.getElementById('aiReply').textContent,
 multi:['aiVoice','aiText','aiMedia','aiCam'].map(id=>!!document.getElementById(id)),
 avatar:document.getElementById('aiAvatar').textContent.trim()}));
console.log(JSON.stringify(out,null,1));
await page.evaluate(()=>document.getElementById('aiPanel').scrollIntoView());
await new Promise(r=>setTimeout(r,500));
await page.screenshot({path:join(root,'ai-presence-proof.png')});
await browser.close();srv.close();
console.log('SCREENSHOT ai-presence-proof.png');
