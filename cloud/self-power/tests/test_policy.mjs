import { createRequire } from 'module';
const require = createRequire(import.meta.url);
const P = require('../ai-policy.js');
const B = require('../colab-bridge.js');
let fail = 0;
const ok = (c, m) => { console.log((c ? 'PASS' : 'FAIL'), m); if (!c) fail++; };
const p = P.trainPolicy(60000, 42);
const ev = P.evaluate(p);
console.log('eval', JSON.stringify(ev));
ok(ev.optimalRate > 0.55 && ev.meanLogRegret < 0.05, 'learned policy near-optimal in simulation');
ok(P.decide(p, {kind:'train',estSeconds:3600,needsGpu:true,quotaHeadroom:.8,userPresent:true,userConsent:true}).action === 'colab', 'train+gpu+user+consent -> colab');
ok(P.decide(p, {kind:'train',estSeconds:3600,needsGpu:true,quotaHeadroom:.8,userPresent:false}).action === 'await-user', 'no user -> await-user (no unattended)');
ok(P.decide(p, {kind:'train',estSeconds:3600,needsGpu:true,quotaHeadroom:.8,userPresent:true}).action === 'await-consent', 'no consent -> await-consent');
ok(P.decide(p, {kind:'infer',estSeconds:.5,needsGpu:false,quotaHeadroom:.8,userPresent:true}).action === 'workers-ai', 'infer -> workers-ai');
const ledger = new B.PowerLedger();
const m = new P.BootMachine(ledger);
await m.go('NEED_POWER'); await m.go('AWAIT_USER'); await m.go('MANIFEST_READY', {id:'job-x'});
let refused = false;
try { await m.go('COLAB_RUNNING', {}); } catch { refused = true; }
ok(refused && m.state === 'MANIFEST_READY', 'COLAB_RUNNING refused without user sign-in');
await m.go('COLAB_RUNNING', {userSignIn:true});
await m.go('CHECKPOINTED'); await m.go('IMPORTING'); await m.go('POWERED');
ok(m.state === 'POWERED', 'boot sequence reaches POWERED');
let illegal = false;
try { await m.go('COLAB_RUNNING', {userSignIn:true}); } catch { illegal = true; }
ok(illegal, 'illegal transition refused');
ok((await ledger.verify()).ok, 'ledger chain valid');
console.log(fail ? 'RESULT FAIL' : 'RESULT PASS');
process.exit(fail ? 1 : 0);
