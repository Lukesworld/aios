import { createRequire } from 'module';
import { readFileSync } from 'fs';
import assert from 'assert';
const P = createRequire(import.meta.url)('../colab-bridge.js');

// routing split
assert.equal(P.route({kind:'train'}).tier, 'heavy');
assert.equal(P.route({kind:'compute', estSeconds:60}).tier, 'heavy');
assert.equal(P.route({kind:'session'}).where, 'cloudflare-do');
assert.equal(P.route({kind:'shard'}).where, 'cloudflare-worker');
assert.equal(P.route({kind:'ai'}).where, 'workers-ai');
assert.equal(P.route({kind:'render'}).where, 'browser');
console.log('route split ok');

// consent gate: no manifest without explicit user consent for Colab
await assert.rejects(() => P.makeManifest({kind:'train', config:'10m'}), /consent/);
const m = await P.makeManifest({kind:'train', config:'10m', estSeconds:3600},
                               {userConsent:true, now:'2026-12-17T17:05:00+08:00'});
assert.match(m.id, /^job-[0-9a-f]{16}$/);
assert.equal(m.consent.keepalive, false);
assert.equal(m.consent.unattended, false);
assert.equal(m.checkpoint.resume, true);
console.log('manifest+consent ok', m.id);

// weights return verification against generated AIC3 fixture
const weights = readFileSync(new URL('./test-weights.bin', import.meta.url));
const sha = await P.sha256hex(weights);
const ok = await P.verifyReturn(m, weights, {step:3400, ema_loss:0.91}, sha);
assert.equal(ok.ok, true); assert.equal(ok.cfg.vocab, 256);
assert.equal((await P.verifyReturn(m, weights, {step:1}, '00'.repeat(32))).ok, false);
assert.equal((await P.verifyReturn(m, new Uint8Array([1,2,3]), {step:1})).ok, false);
assert.equal((await P.verifyReturn(m, weights, {step:0})).ok, false);
console.log('verifyReturn ok sha', sha.slice(0,16), 'cfg', JSON.stringify(ok.cfg));

// power ledger hash chain + tamper detection
const L = new P.PowerLedger();
await L.append('manifest', {id:m.id}, '2026-12-17T17:05:00+08:00');
await L.append('colab-open', {id:m.id}, '2026-12-17T17:06:00+08:00');
await L.append('weights-return', {ok:true, sha}, '2026-12-17T18:00:00+08:00');
assert.equal((await L.verify()).ok, true);
L.entries[1].data.id = 'job-forged';
assert.equal((await L.verify()).ok, false);
console.log('ledger chain+tamper ok');
console.log('PASS');
