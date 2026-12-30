// worker_threads worker: each thread is its own V8 isolate with its
// own heap -- that IS the isolate boundary in Node, no native
// isolated-vm dependency needed. Tasks: hash rows (dedupe), score
// curation verdicts, count tokens. Pure functions, no fs/network:
// model-generated content is data here, never executed.
import { parentPort } from 'node:worker_threads';
import { createHash } from 'node:crypto';

const norm = (s) => String(s).toLowerCase().replace(/\s+/g, ' ').trim();
const sha = (s) => createHash('sha256').update(s).digest('hex');

const TASKS = {
  // Dedupe key per row: normalized-text hash (mirrors assemble.py).
  hash_rows: (rows) => rows.map((r) => ({ id: r.id, hash: sha(norm(r.text ?? '')) })),
  // Curation scoring: length/entropy-ish quality proxy, deterministic.
  score_rows: (rows) => rows.map((r) => {
    const t = norm(r.text ?? '');
    const words = t ? t.split(' ') : [];
    const uniq = new Set(words).size;
    return { id: r.id, words: words.length, uniq_ratio: words.length ? uniq / words.length : 0 };
  }),
  count_tokens: (rows) => rows.map((r) => ({ id: r.id, approx_tokens: Math.ceil((r.text ?? '').length / 4) })),
};

parentPort.on('message', ({ id, task, rows }) => {
  try {
    const fn = TASKS[task];
    if (!fn) throw new Error(`unknown task ${task}`);
    parentPort.postMessage({ id, ok: true, result: fn(rows) });
  } catch (e) {
    parentPort.postMessage({ id, ok: false, error: String(e?.message ?? e) });
  }
});
