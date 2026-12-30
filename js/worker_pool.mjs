// Bounded worker_threads pool for eval/curation in runners.
// Sizing: os.availableParallelism() (4 on Actions runners) -- one
// V8 isolate per core for CPU work; each worker heap capped via
// resourceLimits so a pathological row set OOMs one isolate, not
// the runner. Task timeout terminates+respawns a wedged worker
// (silent fallback: caller gets error, retries on fresh isolate).
import { Worker } from 'node:worker_threads';
import { availableParallelism } from 'node:os';
import { fileURLToPath } from 'node:url';

const WORKER_URL = new URL('./eval_worker.mjs', import.meta.url);

export class WorkerPool {
  constructor({ size = availableParallelism(), heapMB = 256, timeoutMs = 30_000 } = {}) {
    this.size = Math.max(1, size);
    this.heapMB = heapMB;
    this.timeoutMs = timeoutMs;
    this.queue = [];
    this.idle = [];
    this.workers = new Set();
    this.nextId = 1;
    this.stats = { done: 0, failed: 0, respawns: 0, peakBusy: 0 };
    for (let i = 0; i < this.size; i++) this.idle.push(this.spawn());
  }

  spawn() {
    const w = new Worker(WORKER_URL, {
      resourceLimits: { maxOldGenerationSizeMb: this.heapMB, maxYoungGenerationSizeMb: 32 },
    });
    w.busy = false;
    w.pending = null;
    w.on('message', (msg) => {
      const p = w.pending; w.pending = null; w.busy = false;
      clearTimeout(p?.timer);
      if (msg.ok) { this.stats.done++; p?.resolve(msg.result); }
      else { this.stats.failed++; p?.reject(new Error(msg.error)); }
      this.idle.push(w); this.pump();
    });
    w.on('error', (e) => this.replace(w, e));
    this.workers.add(w);
    return w;
  }

  replace(w, err) {
    const p = w.pending; w.pending = null;
    clearTimeout(p?.timer);
    if (p) { this.stats.failed++; p.reject(err); }
    this.workers.delete(w);
    this.idle = this.idle.filter((x) => x !== w);
    w.terminate().catch(() => {});
    this.stats.respawns++;
    this.idle.push(this.spawn());
    this.pump();
  }

  pump() {
    while (this.idle.length && this.queue.length) {
      const w = this.idle.pop();
      const job = this.queue.shift();
      w.busy = true;
      const busy = this.size - this.idle.length;
      this.stats.peakBusy = Math.max(this.stats.peakBusy, busy);
      const timer = setTimeout(
        () => this.replace(w, new Error(`task ${job.task} timed out ${this.timeoutMs}ms`)),
        this.timeoutMs);
      w.pending = { ...job, timer };
      w.postMessage({ id: this.nextId++, task: job.task, rows: job.rows });
    }
  }

  run(task, rows) {
    return new Promise((resolve, reject) => {
      this.queue.push({ task, rows, resolve, reject });
      this.pump();
    });
  }

  // Split rows into size chunks, run in parallel, preserve order.
  async map(task, rows) {
    if (!rows.length) return [];
    const chunk = Math.ceil(rows.length / this.size);
    const parts = [];
    for (let i = 0; i < rows.length; i += chunk) parts.push(rows.slice(i, i + chunk));
    return (await Promise.all(parts.map((p) => this.run(task, p)))).flat();
  }

  async close() {
    await Promise.all([...this.workers].map((w) => w.terminate()));
    this.workers.clear(); this.idle = [];
  }
}

if (process.argv[1] === fileURLToPath(import.meta.url)) {
  const pool = new WorkerPool();
  const rows = Array.from({ length: 1000 }, (_, i) => ({ id: i, text: `row ${i} hello fleet` }));
  console.log('hashed', (await pool.map('hash_rows', rows)).length, pool.stats);
  await pool.close();
}
