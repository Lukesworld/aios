/* Vendor actual xterm.js from node_modules into site/vendor/xterm (offline/PWA).
   Run: npm install && npm run vendor:xterm. Writes hashes; terminal falls back
   to built-in equivalent until vendored files exist. No CDN at runtime. */
import {mkdirSync,copyFileSync,existsSync,writeFileSync,readFileSync} from 'node:fs';
import {createHash} from 'node:crypto';
const src='node_modules/@xterm/xterm', dst='site/vendor/xterm';
if(!existsSync(src)){console.error('xterm not installed: npm install first');process.exit(2)}
mkdirSync(dst,{recursive:true}); const files={};
for(const f of ['lib/xterm.js','css/xterm.css']){const to=dst+'/'+f.split('/').pop();copyFileSync(src+'/'+f,to);const b=readFileSync(to);files[to]={bytes:b.length,sha256:createHash('sha256').update(b).digest('hex')}}
for(const a of ['addon-fit','addon-search','addon-web-links']){const p=`node_modules/@xterm/${a}/lib/${a}.js`;if(existsSync(p)){const to=`${dst}/${a}.js`;copyFileSync(p,to);const b=readFileSync(to);files[to]={bytes:b.length,sha256:createHash('sha256').update(b).digest('hex')}}}
writeFileSync(dst+'/manifest.json',JSON.stringify({package:'@xterm/xterm',vendored:new Date().toISOString(),files},null,2));
console.log('vendored xterm.js',files);
