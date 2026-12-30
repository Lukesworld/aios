import { test } from 'node:test';
import assert from 'node:assert';
import { createRequire } from 'node:module';
import { readFileSync } from 'node:fs';
const C = createRequire(import.meta.url)('./sw-core.js');

test('cache strategy', () => {
  assert.equal(C.strategy('https://x/index.html', 'GET'), 'cache-first');
  assert.equal(C.strategy('https://x/api/ledger', 'GET'), 'network-first');
  assert.equal(C.strategy('https://x/model.gguf', 'GET'), 'network-only');
  assert.equal(C.strategy('https://x/api/ledger', 'POST'), 'network-only');
  assert.match(C.cacheName('shell'), /^aios-shell-/);
});
test('sync queue dedupe + drain', () => {
  let q = C.enqueue([], { id: 'a', url: '/api', body: '{}' });
  q = C.enqueue(q, { id: 'a', url: '/api', body: '{}' });
  assert.equal(q.length, 1);
  assert.equal(C.drainStep(q, true).length, 0);
  assert.equal(C.drainStep(q, false, 1).length, 0); // attempts exhausted
});
test('sw + web worker wiring present', () => {
  const sw = readFileSync(new URL('./service-worker.js', import.meta.url), 'utf8');
  for (const h of ['install', 'activate', 'fetch', 'sync']) assert.match(sw, new RegExp(`addEventListener\\('${h}'`));
  const ww = readFileSync(new URL('./web-worker.js', import.meta.url), 'utf8');
  assert.match(ww, /onmessage/);
});
