import { test } from 'node:test';
import assert from 'node:assert';
import { WorkerPool } from './worker_pool.mjs';
import { runVmTrusted } from './isolate_eval.mjs';

test('pool map preserves order + dedupe hash stable', async () => {
  const pool = new WorkerPool({ size: 4 });
  const rows = Array.from({ length: 500 }, (_, i) => ({ id: i, text: `Row ${i % 10}` }));
  const out = await pool.map('hash_rows', rows);
  assert.equal(out.length, 500);
  assert.equal(out[0].hash, out[10].hash); // normalized dedupe
  assert.notEqual(out[0].hash, out[1].hash);
  await pool.close();
});

test('unknown task rejects, pool survives', async () => {
  const pool = new WorkerPool({ size: 2 });
  await assert.rejects(pool.run('nope', []), /unknown task/);
  assert.equal((await pool.run('count_tokens', [{ id: 1, text: 'abcd' }]))[0].approx_tokens, 1);
  await pool.close();
});

test('vm trusted eval, no process access', () => {
  assert.equal(runVmTrusted('1+2'), 3);
  assert.throws(() => runVmTrusted('process.exit()'));
});
