// Browser dedicated Web Worker: CPU work off the UI thread for the
// AIOS embodiment (hash/dedupe/token-count of candidate rows,
// mirroring js/eval_worker.mjs tasks). One worker per core via
// register.mjs pool; transferable buffers for large row sets.
const norm = (s) => String(s).toLowerCase().replace(/\s+/g, ' ').trim();
async function sha(text) {
  const buf = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(text));
  return [...new Uint8Array(buf)].map((b) => b.toString(16).padStart(2, '0')).join('');
}
self.onmessage = async ({ data: { id, task, rows } }) => {
  try {
    let result;
    if (task === 'hash_rows') {
      result = await Promise.all(rows.map(async (r) => ({ id: r.id, hash: await sha(norm(r.text ?? '')) })));
    } else if (task === 'count_tokens') {
      result = rows.map((r) => ({ id: r.id, approx_tokens: Math.ceil((r.text ?? '').length / 4) }));
    } else throw new Error(`unknown task ${task}`);
    self.postMessage({ id, ok: true, result });
  } catch (e) {
    self.postMessage({ id, ok: false, error: String(e?.message ?? e) });
  }
};
