/* AIOS self-powering loop — bridge protocol + UI.
   Split: browser=viewport/input/cache · Cloudflare DO=always-on session ·
   Workers=deterministic shards · Workers AI=burst brain · Colab=heavy power
   (user sign-in + user run only; NO keepalive, NO unattended server, NO
   multi-account, NO disconnect bypass — checkpoint/resume is the design).
   Works in browser (window.AIOSPower) and Node (module.exports) for tests. */
(function (root, factory) {
  const api = factory();
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  else root.AIOSPower = api;
})(typeof self !== 'undefined' ? self : this, function () {
  'use strict';
  const TIERS = {
    viewport: { where: 'browser', role: 'GUI viewport, touch/trackpad, PWA cache, offline WASM fallback' },
    session:  { where: 'cloudflare-do', role: 'always-on AIOS session, 30s CPU/msg, ~28.2 object-h/day free' },
    shard:    { where: 'cloudflare-worker', role: 'deterministic <=8ms shards, 100k req/day pooled' },
    ai:       { where: 'workers-ai', role: 'burst brain, 10k neurons/day free' },
    heavy:    { where: 'colab', role: 'GPU training/heavy jobs, ~12h max session, checkpoint/resume' },
  };
  /* Route a job to its tier. Pure function — the power router. */
  function route(job) {
    if (!job || !job.kind) throw new Error('job.kind required');
    if (job.kind === 'train' || job.kind === 'heavy' || (job.estSeconds || 0) > 25)
      return { tier: 'heavy', ...TIERS.heavy, needsUserRun: true };
    if (job.kind === 'session' || job.kind === 'vm') return { tier: 'session', ...TIERS.session };
    if (job.kind === 'ai' || job.kind === 'infer-burst') return { tier: 'ai', ...TIERS.ai };
    if (job.kind === 'shard' || job.kind === 'compute') return { tier: 'shard', ...TIERS.shard };
    if (job.kind === 'render' || job.kind === 'input') return { tier: 'viewport', ...TIERS.viewport };
    throw new Error('unknown job kind: ' + job.kind);
  }
  async function sha256hex(data) {
    const buf = typeof data === 'string' ? new TextEncoder().encode(data) : data;
    if (typeof crypto !== 'undefined' && crypto.subtle) {
      const h = await crypto.subtle.digest('SHA-256', buf);
      return [...new Uint8Array(h)].map(b => b.toString(16).padStart(2, '0')).join('');
    }
    return require('crypto').createHash('sha256').update(Buffer.from(buf)).digest('hex');
  }
  /* Job manifest: what AIOS asks the outside engine to do, and what must
     come back. Content-addressed id; consent block is mandatory for Colab. */
  async function makeManifest(job, opts = {}) {
    const r = route(job);
    if (r.needsUserRun && opts.userConsent !== true)
      throw new Error('heavy/Colab job requires explicit user consent + user sign-in/run');
    const body = {
      v: 1, kind: job.kind, tier: r.tier, config: job.config || '10m',
      steps: job.steps || null, estSeconds: job.estSeconds || null,
      checkpoint: { dir: 'aios-ckpt-' + (job.config || '10m'), everySteps: 250, resume: true },
      returns: ['weights_int8.bin (AIC3)', 'progress.json'],
      consent: r.needsUserRun
        ? { userSignIn: true, userRun: true, keepalive: false, unattended: false, multiAccount: false }
        : { userSignIn: false },
      created: opts.now || new Date().toISOString(),
    };
    body.id = 'job-' + (await sha256hex(JSON.stringify(body))).slice(0, 16);
    return body;
  }
  /* Verify returned weights: AIC3 magic + cfg sane + sha matches manifest
     expectation when given + progress step sane. Refuses anything else. */
  async function verifyReturn(manifest, weights, progress, expectedSha) {
    const b = weights instanceof Uint8Array ? weights : new Uint8Array(weights);
    if (b.length < 28 || String.fromCharCode(...b.slice(0, 4)) !== 'AIC3')
      return { ok: false, why: 'not AIC3 weights' };
    const dv = new DataView(b.buffer, b.byteOffset, b.byteLength);
    const cfg = { vocab: dv.getInt32(4, true), ctx: dv.getInt32(8, true), d: dv.getInt32(12, true),
                  layers: dv.getInt32(16, true), heads: dv.getInt32(20, true), ffn: dv.getInt32(24, true) };
    if (cfg.vocab !== 256 || cfg.d <= 0 || cfg.d % cfg.heads !== 0)
      return { ok: false, why: 'bad AIC3 cfg', cfg };
    const sha = await sha256hex(b);
    if (expectedSha && sha !== expectedSha) return { ok: false, why: 'sha256 mismatch', sha };
    if (!progress || !(progress.step > 0)) return { ok: false, why: 'progress missing/step<=0', sha, cfg };
    return { ok: true, sha, cfg, bytes: b.length, step: progress.step,
             emaLoss: progress.ema_loss ?? null, job: manifest && manifest.id };
  }
  /* Power ledger: hash-chained record of every borrow/return. Tamper-evident. */
  class PowerLedger {
    constructor() { this.entries = []; }
    async append(type, data, now) {
      const prev = this.entries.length ? this.entries[this.entries.length - 1].hash : 'genesis';
      const e = { seq: this.entries.length, type, data, prev, at: now || new Date().toISOString() };
      e.hash = await sha256hex(JSON.stringify([e.seq, e.type, e.data, e.prev, e.at]));
      this.entries.push(e); return e;
    }
    async verify() {
      let prev = 'genesis';
      for (const e of this.entries) {
        if (e.prev !== prev) return { ok: false, at: e.seq, why: 'prev mismatch' };
        const h = await sha256hex(JSON.stringify([e.seq, e.type, e.data, e.prev, e.at]));
        if (h !== e.hash) return { ok: false, at: e.seq, why: 'hash mismatch' };
        prev = e.hash;
      }
      return { ok: true, entries: this.entries.length, head: prev };
    }
  }
  /* Browser UI panel. Colab opens ONLY from a user click; weights return via
     user file pick (Drive download). No timers keeping anything alive. */
  function mount(el, opts = {}) {
    if (typeof document === 'undefined') throw new Error('mount needs a browser');
    const ledger = opts.ledger || new PowerLedger();
    el.innerHTML =
      '<div class="aios-power"><h3>Self-powering loop</h3>' +
      '<p>Browser viewport · Cloudflare DO session + shards/AI · Colab heavy power (your sign-in, your run).</p>' +
      '<label>Config <select id="ap-cfg"><option>10m</option><option>30m</option></select></label> ' +
      '<button id="ap-manifest">Create job manifest</button> ' +
      '<button id="ap-colab" disabled>Open Colab (you sign in + run)</button> ' +
      '<label>Return weights <input id="ap-weights" type="file" accept=".bin"></label>' +
      '<pre id="ap-status">idle</pre></div>';
    const $ = id => el.querySelector(id);
    let manifest = null;
    $('#ap-manifest').onclick = async () => {
      manifest = await makeManifest(
        { kind: 'train', config: $('#ap-cfg').value, estSeconds: 3600 }, { userConsent: true });
      await ledger.append('manifest', { id: manifest.id, tier: manifest.tier });
      $('#ap-status').textContent = JSON.stringify(manifest, null, 1);
      $('#ap-colab').disabled = false;
    };
    $('#ap-colab').onclick = async () => {           /* user gesture only */
      await ledger.append('colab-open', { id: manifest && manifest.id });
      window.open('https://colab.research.google.com/', '_blank', 'noopener');
    };
    $('#ap-weights').onchange = async ev => {
      const f = ev.target.files[0]; if (!f) return;
      const buf = new Uint8Array(await f.arrayBuffer());
      const r = await verifyReturn(manifest, buf, { step: 1 });
      await ledger.append('weights-return', { ok: r.ok, sha: r.sha || null, bytes: buf.length });
      $('#ap-status').textContent = JSON.stringify(r, null, 1) +
        '\nledger: ' + JSON.stringify(await ledger.verify());
      if (r.ok && opts.onWeights) opts.onWeights(buf, r);
    };
    return { ledger, getManifest: () => manifest };
  }
  return { TIERS, route, makeManifest, verifyReturn, PowerLedger, sha256hex, mount };
});
