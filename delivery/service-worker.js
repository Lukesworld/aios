// AIOS delivery service worker: offline shell, runtime cache,
// background sync for ledger posts. Delivery only -- no model
// inference, no Workers AI. Deploy needs Fleet Admiral yes.
importScripts('sw-core.js');
const C = self.AIOS_SW_CORE;
const SHELL = ['/', '/index.html', '/web-worker.js', '/register.mjs'];

self.addEventListener('install', (e) => {
  e.waitUntil(caches.open(C.cacheName('shell')).then((c) => c.addAll(SHELL)).then(() => self.skipWaiting()));
});
self.addEventListener('activate', (e) => {
  e.waitUntil(caches.keys()
    .then((keys) => Promise.all(keys.filter((k) => !k.endsWith(C.VERSION)).map((k) => caches.delete(k))))
    .then(() => self.clients.claim()));
});
self.addEventListener('fetch', (e) => {
  const s = C.strategy(e.request.url, e.request.method);
  if (s === 'network-only') return;
  if (s === 'cache-first') {
    e.respondWith(caches.match(e.request).then((hit) => hit || fetch(e.request).then((res) => {
      const copy = res.clone();
      caches.open(C.cacheName('runtime')).then((c) => c.put(e.request, copy));
      return res;
    })));
  } else { // network-first, offline fallback
    e.respondWith(fetch(e.request).catch(() => caches.match(e.request)));
  }
});
self.addEventListener('sync', (e) => {
  if (e.tag === 'aios-ledger-sync') e.waitUntil(drainSyncQueue());
});
async function drainSyncQueue() {
  const cache = await caches.open(C.cacheName('sync'));
  const stored = await cache.match('/sync-queue.json');
  let queue = stored ? await stored.json() : [];
  while (queue.length) {
    const head = queue[0];
    let ok = false;
    try { ok = (await fetch(head.url, { method: 'POST', body: head.body })).ok; } catch { ok = false; }
    const next = C.drainStep(queue, ok, 5);
    if (!ok && next.length === queue.length) break; // retry next sync event
    queue = next;
  }
  await cache.put('/sync-queue.json', new Response(JSON.stringify(queue)));
}
