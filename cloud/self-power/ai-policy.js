/* AIOS power AI — policy + state machine for booting Colab.
   The AI decides WHERE a job runs (local / shard / Workers AI / DO session /
   Colab heavy) and drives the Colab boot sequence. Hard guards, not learned:
   Colab requires explicit user consent + user sign-in/run; no keepalive, no
   unattended server, no multi-account, no disconnect bypass. The learned
   part is a tabular Q-policy trained on simulated episodes (deterministic
   seed) so routing improves with observed cost/latency/quota.
   Browser (window.AIOSPolicy) + Node (module.exports). */
(function (root, factory) {
  const api = factory();
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  else root.AIOSPolicy = api;
})(typeof self !== 'undefined' ? self : this, function () {
  'use strict';
  const ACTIONS = ['local', 'shard', 'workers-ai', 'do-session', 'colab'];
  /* Observation -> discrete state. Features: job size bucket, GPU need,
     latency sensitivity, quota headroom, user present. */
  function discretize(o) {
    const size = o.estSeconds <= 0.01 ? 0 : o.estSeconds <= 25 ? 1 : o.estSeconds <= 600 ? 2 : 3;
    return [o.kind, size, o.needsGpu ? 1 : 0, o.latencySensitive ? 1 : 0,
            o.quotaHeadroom > 0.2 ? 1 : 0, o.userPresent ? 1 : 0].join(',');
  }
  /* Ground-truth cost model used ONLY to train/evaluate in simulation.
     Reward = -(time cost + quota cost + user-friction). Colab is powerful
     but friction-heavy and unavailable without the user. */
  function trueCost(o, a) {
    const t = o.estSeconds;
    switch (a) {
      case 'local':      return o.needsGpu ? 1e6 : t * 1.0;
      case 'shard':      return o.needsGpu || t > 25 ? 1e6 : 0.05 + t * 0.3 + (o.quotaHeadroom > 0.2 ? 0 : 50);
      case 'workers-ai': return o.kind === 'infer' ? 0.4 + (o.quotaHeadroom > 0.2 ? 0 : 80) : 1e6;
      case 'do-session': return o.needsGpu || t > 1800 ? 1e6 : 0.2 + t * 0.15;
      case 'colab':      return !o.userPresent ? 1e6 : 120 + t * 0.02; /* sign-in/run friction */
    }
    return 1e6;
  }
  function mulberry32(seed) {
    return function () {
      seed |= 0; seed = seed + 0x6D2B79F5 | 0;
      let x = Math.imul(seed ^ seed >>> 15, 1 | seed);
      x = x + Math.imul(x ^ x >>> 7, 61 | x) ^ x;
      return ((x ^ x >>> 14) >>> 0) / 4294967296;
    };
  }
  function sampleObs(rng) {
    const kinds = ['infer', 'compute', 'train', 'session', 'render'];
    const kind = kinds[Math.floor(rng() * kinds.length)];
    return {
      kind,
      estSeconds: kind === 'train' ? 600 + rng() * 20000
        : kind === 'infer' ? 0.1 + rng() * 2
        : Math.pow(10, -2 + rng() * 3.5),
      needsGpu: kind === 'train' || rng() < 0.15,
      latencySensitive: rng() < 0.4,
      quotaHeadroom: rng(),
      userPresent: rng() < 0.7,
    };
  }
  /* Train Q-table on simulated episodes. Deterministic for a given seed. */
  function trainPolicy(episodes = 20000, seed = 42) {
    const rng = mulberry32(seed);
    const Q = {}; const alpha = 0.2, gamma = 0; /* contextual bandit: routing has no next-state coupling */
    const q = s => Q[s] || (Q[s] = ACTIONS.map(() => 0));
    for (let i = 0; i < episodes; i++) {
      const o = sampleObs(rng); const s = discretize(o);
      const eps = Math.max(0.02, 0.3 * (1 - i / episodes));
      let a = Math.floor(rng() * ACTIONS.length);
      if (rng() >= eps) { const row = q(s); a = row.indexOf(Math.max(...row)); }
      const reward = -Math.log10(1 + trueCost(o, ACTIONS[a]));
      const o2 = sampleObs(rng); const next = Math.max(...q(discretize(o2)));
      q(s)[a] += alpha * (reward + gamma * next - q(s)[a]);
    }
    return { Q, episodes, seed, trainedAt: new Date().toISOString() };
  }
  function evaluate(policy, n = 2000, seed = 7) {
    const rng = mulberry32(seed); let optimal = 0, regret = 0;
    for (let i = 0; i < n; i++) {
      const o = sampleObs(rng);
      const costs = ACTIONS.map(a => trueCost(o, a));
      const best = Math.min(...costs);
      const act = decide(policy, o).action;
      const chosen = act.startsWith('await') ? best : costs[ACTIONS.indexOf(act)];
      if (chosen === best) optimal++;
      regret += Math.log10(1 + chosen) - Math.log10(1 + best);
    }
    return { optimalRate: optimal / n, meanLogRegret: regret / n, n };
  }
  /* Decide, with hard guards overriding the learned policy. */
  function decide(policy, o) {
    if (o.needsGpu && o.estSeconds > 25 && !o.userPresent)
      return { action: 'await-user', why: 'heavy GPU job needs Ben present to sign in + run Colab' };
    const row = policy && policy.Q[discretize(o)];
    let action = row ? ACTIONS[row.indexOf(Math.max(...row))] : heuristic(o);
    if (action === 'colab' && !o.userPresent) action = 'await-user';
    if (action === 'colab' && o.userConsent !== true)
      return { action: 'await-consent', why: 'Colab requires explicit user consent' };
    return { action, why: row ? 'learned Q-policy' : 'heuristic fallback (untrained state)' };
  }
  function heuristic(o) {
    if (o.kind === 'train' || o.needsGpu || o.estSeconds > 25) return 'colab';
    if (o.kind === 'infer') return 'workers-ai';
    if (o.kind === 'session') return 'do-session';
    if (o.estSeconds <= 0.01) return 'local';
    return 'shard';
  }
  /* Colab boot state machine. Transitions are explicit and auditable;
     every transition is meant to be appended to the PowerLedger. */
  const STATES = ['IDLE', 'NEED_POWER', 'AWAIT_USER', 'MANIFEST_READY',
                  'COLAB_RUNNING', 'CHECKPOINTED', 'IMPORTING', 'POWERED', 'FAILED'];
  class BootMachine {
    constructor(ledger) { this.state = 'IDLE'; this.ledger = ledger || null; this.history = []; }
    async go(to, data = {}) {
      const legal = {
        IDLE: ['NEED_POWER'], NEED_POWER: ['AWAIT_USER', 'MANIFEST_READY', 'FAILED'],
        AWAIT_USER: ['MANIFEST_READY', 'FAILED'], MANIFEST_READY: ['COLAB_RUNNING', 'FAILED'],
        COLAB_RUNNING: ['CHECKPOINTED', 'IMPORTING', 'FAILED'],
        CHECKPOINTED: ['COLAB_RUNNING', 'IMPORTING', 'FAILED'],
        IMPORTING: ['POWERED', 'FAILED'], POWERED: ['IDLE', 'NEED_POWER'],
        FAILED: ['IDLE', 'NEED_POWER'],
      };
      if (!legal[this.state].includes(to))
        throw new Error('illegal transition ' + this.state + ' -> ' + to);
      if (to === 'COLAB_RUNNING' && data.userSignIn !== true)
        throw new Error('Colab boot requires user sign-in (no unattended/keepalive)');
      const from = this.state; this.state = to;
      this.history.push({ from, to, at: new Date().toISOString(), data });
      if (this.ledger) await this.ledger.append('boot-transition', { from, to, ...data });
      return this.state;
    }
  }
  return { ACTIONS, STATES, discretize, trueCost, sampleObs, trainPolicy, evaluate, decide, heuristic, BootMachine };
});
