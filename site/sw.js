// AIOS Service Worker: offline cache for demo assets.
const CACHE='aios-v17';
const ASSETS=['/?v=17','/vcomputer.js?v=17','/vcomputer-wasm.js?v=17','/vcomputer.wasm?v=17','/snapshot.js?v=17','/fb-ready.webp','/guest.img?v=17','/state.img?v=17','/aios-terminal.js?v=17','/vgpu2.js?v=17','/manifest.webmanifest','/icon-192.png','/icon-512.png'];
// Cache per-asset, not addAll: one missing optional asset (e.g. /img/* in the
// localhost PWA bundle) must not reject the whole install and kill offline.
self.addEventListener('install',e=>{e.waitUntil(caches.open(CACHE).then(c=>Promise.allSettled(ASSETS.map(a=>c.add(a)))).then(()=>self.skipWaiting()))});
self.addEventListener('activate',e=>{e.waitUntil(caches.keys().then(ks=>Promise.all(ks.filter(k=>k!==CACHE).map(k=>caches.delete(k)))).then(()=>self.clients.claim()))});
self.addEventListener('fetch',e=>{
  const u=new URL(e.request.url);
  if(e.request.method!=='GET'||u.origin!==location.origin) return;
  // download/ISO: network first (large), cache fallback
  if(u.pathname==='/download'||u.pathname==='/aios.iso'){
    e.respondWith(fetch(e.request).then(r=>{const c=r.clone();caches.open(CACHE).then(cache=>cache.put(e.request,c));return r;}).catch(()=>caches.match(e.request)));
    return;
  }
  const fresh=e.request.mode==='navigate'||/\.(html|js|wasm|img|webmanifest)$/.test(u.pathname)||u.pathname==='/';
  if(fresh){e.respondWith(fetch(e.request).then(r=>{
    if(r.ok){const c=r.clone();caches.open(CACHE).then(cache=>cache.put(e.request,c));}
    return r;}).catch(()=>caches.match(e.request,{ignoreSearch:true})));return;}
  e.respondWith(caches.match(e.request).then(hit=>hit||fetch(e.request).then(r=>{
    if(r.ok){const c=r.clone();caches.open(CACHE).then(cache=>cache.put(e.request,c));}
    return r;
  })));
});
