// Pure service-worker logic, shared by service-worker.js
// (importScripts) and Node tests (require). No browser globals here.
(function (root) {
  'use strict';
  var VERSION = 'gen0-v1';
  function cacheName(kind) { return 'aios-' + kind + '-' + VERSION; }
  // Cache-first: app shell + static assets. Network-first: API/ledger
  // reads (freshness), falling back to cache offline. Never cache
  // POSTs, auth, or range/model downloads (huge, hash-verified elsewhere).
  function strategy(url, method) {
    if (method !== 'GET') return 'network-only';
    var path = new URL(url, 'https://aios.invalid').pathname;
    if (/\.(gguf|bin|pt)$/.test(path)) return 'network-only';
    if (path.startsWith('/api/') || path.endsWith('ledger.jsonl')) return 'network-first';
    return 'cache-first';
  }
  // Background-sync queue reducer: enqueue ledger/artefact posts made
  // offline, drain FIFO, drop after maxAttempts (ledgered upstream).
  function enqueue(queue, item) {
    if (queue.some(function (q) { return q.id === item.id; })) return queue; // dedupe
    return queue.concat([{ id: item.id, url: item.url, body: item.body, attempts: 0 }]);
  }
  function drainStep(queue, ok, maxAttempts) {
    if (!queue.length) return queue;
    var head = queue[0];
    if (ok) return queue.slice(1);
    if (head.attempts + 1 >= (maxAttempts || 5)) return queue.slice(1);
    return [Object.assign({}, head, { attempts: head.attempts + 1 })].concat(queue.slice(1));
  }
  var api = { VERSION: VERSION, cacheName: cacheName, strategy: strategy, enqueue: enqueue, drainStep: drainStep };
  if (typeof module !== 'undefined') module.exports = api;
  root.AIOS_SW_CORE = api;
})(typeof self !== 'undefined' ? self : globalThis);
