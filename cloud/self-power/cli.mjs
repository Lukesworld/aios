#!/usr/bin/env node
/* AIOS self-power CLI — CLI-FIRST. The terminal is the product interface.
   One user action: a single Google login (browser only as Google's auth
   surface, unavoidable). Everything else: this CLI + the AI policy.
   No keepalive, no unattended server, no multi-account, no disconnect
   bypass — Colab run is user-initiated, checkpoint/resume is the design.

   aios-power login              print/open the ONE Google login step
   aios-power boot [10m|30m]     AI policy decides -> manifest -> Colab flow XYZ
   aios-power status             state machine + ledger + policy
   aios-power decide <kind> <s> [--gpu] [--user] [--consent]
   aios-power train-policy [n]   train the routing AI (simulated episodes)
   aios-power monitor <progress.json>   read checkpoint progress, ledger it
   aios-power import <weights.bin> <progress.json>   verify + ledger + POWERED
   aios-power ledger             verify + show power ledger
   aios-power doctor             checks: policy, notebook package, state
   aios-power train-plan         optimized Colab plan + estimates
   aios-power pkg <list|installed|install|update|remove|verify|rollback> [name] [ver]
   State: state.json beside this file (override AIOS_POWER_STATE). */
import { createRequire } from 'module';
import { readFileSync, writeFileSync, existsSync } from 'fs';
import { dirname, join } from 'path';
import { fileURLToPath } from 'url';
import { execFile } from 'child_process';
const require = createRequire(import.meta.url);
const here = dirname(fileURLToPath(import.meta.url));
const bridge = require(join(here, 'colab-bridge.js'));
const policy = require(join(here, 'ai-policy.js'));
const policyPath = join(here, 'policy.json');
const statePath = process.env.AIOS_POWER_STATE || join(here, 'state.json');
const COLAB = 'https://colab.research.google.com/';
const args = process.argv.slice(2);
const flag = n => args.includes('--' + n);
const opt = (n, d) => { const i = args.indexOf('--' + n); return i >= 0 ? args[i + 1] : d; };

function loadState() {
  if (existsSync(statePath)) return JSON.parse(readFileSync(statePath));
  return { machine: 'IDLE', history: [], ledger: [], manifest: null, powered: null };
}
function saveState(s) { writeFileSync(statePath, JSON.stringify(s, null, 1)); }
function ledgerOf(s) { const l = new bridge.PowerLedger(); l.entries = s.ledger; return l; }
async function transition(s, to, data = {}) {
  const m = new policy.BootMachine(ledgerOf(s));
  m.state = s.machine; m.history = s.history;
  await m.go(to, data);
  s.machine = m.state; s.history = m.history; s.ledger = m.ledger.entries;
  saveState(s);
}
const loadPolicy = () => existsSync(policyPath) ? JSON.parse(readFileSync(policyPath)) : null;
function ensurePolicy() {
  let p = loadPolicy();
  if (!p) { p = policy.trainPolicy(60000); writeFileSync(policyPath, JSON.stringify(p, null, 1)); }
  return p;
}

const cmd = args[0] || 'status';
try {
  if (cmd === 'login') {
    console.log('ONE user action — Google login (auth surface only, not the interface):');
    console.log('  ' + COLAB);
    console.log('Sign in with your Google account, then come back to this terminal:');
    console.log('  aios-power boot 10m');
    if (flag('open')) execFile('xdg-open', [COLAB], () => {});
  } else if (cmd === 'boot') {
    const config = args[1] || '10m';
    const p = ensurePolicy();
    const d = policy.decide(p, { kind: 'train', estSeconds: 3600, needsGpu: true,
      latencySensitive: false, quotaHeadroom: parseFloat(opt('quota', '0.8')),
      userPresent: true, userConsent: flag('consent') });
    console.log('AI policy decision:', JSON.stringify(d));
    if (d.action === 'await-consent') {
      console.log('Colab needs your explicit consent. Re-run: aios-power boot ' + config + ' --consent');
      process.exit(3);
    }
    if (d.action !== 'colab') { console.log('Policy routed elsewhere:', d.action); process.exit(0); }
    const s = loadState();
    if (s.machine === 'POWERED' || s.machine === 'FAILED') await transition(s, 'IDLE');
    await transition(s, 'NEED_POWER', { job: 'train ' + config });
    await transition(s, 'AWAIT_USER', { prompt: 'one Google login + run notebook' });
    s.manifest = await bridge.makeManifest(
      { kind: 'train', config, estSeconds: 3600 }, { userConsent: true });
    saveState(s);
    await transition(s, 'MANIFEST_READY', { id: s.manifest.id, config });
    console.log('Manifest', s.manifest.id, '| checkpoint dir', s.manifest.checkpoint.dir,
      'every', s.manifest.checkpoint.everySteps, 'steps (resume-safe)');
    console.log('Colab flow — XYZ, your one login:');
    console.log('  X  Open ' + COLAB + '  (sign in — the only browser step)');
    console.log('  Y  File > Upload notebook: ~/workspace/ai-os/ai-core-colab/aios_train_colab.ipynb');
    console.log('     Runtime > Change runtime type > GPU (T4). Upload train_colab.py + prepare_data.py (Files panel).');
    console.log('  Z  Run all cells. Leave tab open; if it disconnects, rerun the train cell — resumes from Drive.');
    console.log('Then back here:  aios-power import <weights_int8.bin> <progress.json>');
    if (flag('open')) execFile('xdg-open', [COLAB], () => {});
  } else if (cmd === 'running') {           /* user confirms notebook is running */
    const s = loadState();
    await transition(s, 'COLAB_RUNNING', { userSignIn: true, userRun: true });
    console.log('state COLAB_RUNNING — monitor: aios-power monitor <progress.json>');
  } else if (cmd === 'monitor') {
    const s = loadState();
    const prog = JSON.parse(readFileSync(args[1]));
    if (s.machine === 'COLAB_RUNNING') await transition(s, 'CHECKPOINTED', { step: prog.step });
    const l = ledgerOf(s);
    await l.append('checkpoint', { step: prog.step, ema_loss: prog.ema_loss ?? null });
    s.ledger = l.entries; saveState(s);
    console.log('checkpoint step', prog.step, 'ema_loss', prog.ema_loss ?? 'n/a',
      '| state', s.machine, '| ledger entries', s.ledger.length);
  } else if (cmd === 'import') {
    const s = loadState();
    const weights = new Uint8Array(readFileSync(args[1]));
    const prog = JSON.parse(readFileSync(args[2]));
    if (s.machine === 'COLAB_RUNNING' || s.machine === 'CHECKPOINTED')
      await transition(s, 'IMPORTING', { bytes: weights.length });
    const r = await bridge.verifyReturn(s.manifest, weights, prog);
    const l = ledgerOf(s);
    await l.append('weights-return', { ok: r.ok, sha: r.sha || null, bytes: weights.length, step: prog.step });
    s.ledger = l.entries;
    if (!r.ok) { saveState(s); console.log('IMPORT REFUSED:', JSON.stringify(r)); process.exit(1); }
    s.powered = { sha: r.sha, bytes: r.bytes, cfg: r.cfg, step: r.step, at: new Date().toISOString() };
    saveState(s);
    if (s.machine === 'IMPORTING') await transition(s, 'POWERED', { sha: r.sha });
    console.log('POWERED — weights verified AIC3', r.bytes, 'B sha256', r.sha.slice(0, 16) + '…',
      'cfg d=' + r.cfg.d, 'layers=' + r.cfg.layers, 'step', r.step);
    console.log('ledger', JSON.stringify(await ledgerOf(loadState()).verify()));
  } else if (cmd === 'decide') {
    const o = { kind: args[1] || 'compute', estSeconds: parseFloat(args[2] || '1'),
      needsGpu: flag('gpu'), latencySensitive: flag('latency'),
      quotaHeadroom: parseFloat(opt('quota', '0.8')),
      userPresent: flag('user'), userConsent: flag('consent') };
    console.log(JSON.stringify({ obs: o, ...policy.decide(ensurePolicy(), o) }, null, 1));
  } else if (cmd === 'train-policy') {
    const p = policy.trainPolicy(parseInt(args[1] || '60000', 10));
    writeFileSync(policyPath, JSON.stringify(p, null, 1));
    console.log('trained', p.episodes, 'episodes; states', Object.keys(p.Q).length);
    console.log('eval', JSON.stringify(policy.evaluate(p)));
  } else if (cmd === 'ledger') {
    const s = loadState();
    console.log(JSON.stringify(await ledgerOf(s).verify()));
    for (const e of s.ledger) console.log(e.seq, e.type, JSON.stringify(e.data), e.hash.slice(0, 12));
  } else if (cmd === 'train-plan') {
    console.log([
      'sequence: 1 optimize computer  2 hop on domain computer  3 Colab model flow',
      'optimized trainer: batch64 accum2 (65,536 tok/step), torch.compile, bf16+TF32,',
      '  vectorized batch, 1 GPU sync/step, eval/500 + best.pt, atomic checkpoint/250,',
      '  deduped corpus + manifest, AIC3 int8 + sha256 manifest, top-k generate',
      '10m ~11M params 3,400 steps ~220M tok est 1-2h free T4 (compile warmup incl.)',
      '30m ~31M params 10,000 steps ~620M tok est 4-7h / 2 sessions resume',
      'gate: Ben one Google login + run notebook; no login/upload/spend by Muse'].join('\n'));
  } else if (cmd === 'pkg') {
    const { pkg } = await import(join(here, 'aios-pkg.mjs'));
    console.log(pkg(args[1] || 'list', args[2], args[3]));
  } else if (cmd === 'doctor') {
    const nb = join(here, '../../ai-os/ai-core-colab/aios_train_colab.ipynb');
    console.log('policy:', loadPolicy() ? 'trained' : 'untrained (boot auto-trains)');
    console.log('colab notebook:', existsSync(nb) ? 'present ' + nb : 'MISSING');
    console.log('state:', loadState().machine, '| state file', statePath);
    console.log('tiers:', Object.entries(bridge.TIERS).map(([k, v]) => k + '->' + v.where).join(' '));
  } else if (cmd === 'status') {
    const s = loadState();
    console.log('state', s.machine,
      '| manifest', s.manifest ? s.manifest.id : 'none',
      '| ledger entries', s.ledger.length,
      '| powered', s.powered ? s.powered.sha.slice(0, 16) + '… step ' + s.powered.step : 'no');
    console.log('next:', { IDLE: 'aios-power boot 10m --consent', NEED_POWER: 'aios-power boot',
      AWAIT_USER: 'one Google login, then aios-power running',
      MANIFEST_READY: 'Colab XYZ (see boot output), then aios-power running',
      COLAB_RUNNING: 'aios-power monitor <progress.json>',
      CHECKPOINTED: 'aios-power import <weights> <progress.json>',
      IMPORTING: 'aios-power import <weights> <progress.json>',
      POWERED: 'done — weights in AIOS; boot again to retrain', FAILED: 'aios-power boot' }[s.machine]);
  } else { console.error('unknown command:', cmd); process.exit(2); }
} catch (e) { console.error('error:', e.message); process.exit(1); }
