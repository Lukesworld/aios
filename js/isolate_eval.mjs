// V8 isolate evaluation for model-generated JS.
//
// Options measured/designed:
// 1. Node vm contexts: same isolate, NO security boundary (Node docs:
//    vm is not a security mechanism), no heap cap, sync timeout only.
//    Fast context creation, unsafe for untrusted code.
// 2. worker_threads: each thread = own V8 isolate + heap, capped via
//    resourceLimits, hard-killable on timeout. Real boundary vs
//    runaway CPU/memory; still same OS process (not OS sandbox).
// 3. isolated-vm (native): true per-isolate heap limits + timeout in
//    process, but native build dependency on every runner, project
//    maintenance risk, and worker_threads already gives isolate+cap.
// 4. Cloudflare Workers: V8 isolates at edge for DELIVERY layer only
//    (static AIOS shell, cache, routing). No Workers AI/Neurons in
//    architecture (Fleet Admiral correction). Design in
//    delivery/ISOLATES.md; nothing deployed without Ben yes.
//
// Verdict logic in bench output: adopt worker_threads isolates now;
// vm only for trusted templates; isolated-vm rejected unless a
// measured need for in-process untrusted JS appears (model JS eval
// currently runs via restricted Python evaluator + execution tests,
// JS candidates are data, not executed -- keep it that way).
import vm from 'node:vm';
import { WorkerPool } from './worker_pool.mjs';

export function runVmTrusted(code, timeoutMs = 100) {
  // TRUSTED code only. Frozen empty global, no require/process.
  const ctx = vm.createContext(Object.freeze({}));
  return new vm.Script(code).runInContext(ctx, { timeout: timeoutMs });
}

export async function benchIsolates(rows = 20000) {
  const data = Array.from({ length: rows }, (_, i) => ({ id: i, text: `candidate row ${i} with some words to hash and score` }));
  const t0 = performance.now();
  const ctx = vm.createContext({});
  new vm.Script('1+1').runInContext(ctx);
  const vmCreateMs = performance.now() - t0;

  const pool = new WorkerPool();
  const t1 = performance.now();
  const hashed = await pool.map('hash_rows', data);
  const poolMs = performance.now() - t1;
  const stats = { ...pool.stats, size: pool.size, heapMB: pool.heapMB };
  await pool.close();

  const { createHash } = await import('node:crypto');
  const t2 = performance.now();
  for (const r of data) createHash('sha256').update(r.text.toLowerCase()).digest('hex');
  const serialMs = performance.now() - t2;
  return { rows, hashed: hashed.length, vmCreateMs, poolMs, serialMs, stats };
}

if (import.meta.url === `file://${process.argv[1]}`) {
  console.log(JSON.stringify(await benchIsolates(), null, 2));
}
