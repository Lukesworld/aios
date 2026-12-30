// Browser entry: register service worker + web-worker pool sized
// to hardwareConcurrency (capped 8: phone thermals/memory).
export async function registerAIOS() {
  if ('serviceWorker' in navigator) {
    const reg = await navigator.serviceWorker.register('/service-worker.js');
    if ('sync' in reg) await reg.sync.register('aios-ledger-sync').catch(() => {});
    return reg;
  }
  return null;
}
export class WebWorkerPool {
  constructor(size = Math.min(navigator.hardwareConcurrency || 4, 8)) {
    this.workers = Array.from({ length: size }, () => new Worker('/web-worker.js'));
    this.next = 0; this.seq = 1; this.pending = new Map();
    for (const w of this.workers) w.onmessage = ({ data }) => {
      const p = this.pending.get(data.id); this.pending.delete(data.id);
      data.ok ? p.resolve(data.result) : p.reject(new Error(data.error));
    };
  }
  run(task, rows) {
    const id = this.seq++;
    const w = this.workers[this.next++ % this.workers.length];
    return new Promise((resolve, reject) => {
      this.pending.set(id, { resolve, reject });
      w.postMessage({ id, task, rows });
    });
  }
}
