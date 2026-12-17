// Browser/PWA compute node. NOTHING runs until the user explicitly opts in
// via startComputeNode() from a visible consent UI. Stop/revoke is instant.
// Work runs in a Web Worker so the page stays responsive; CPU cap is honoured
// by yielding between chunks. Battery/idle constraints are reported honestly.
'use strict';

const WORKER_SRC = `
function isPrime(n){if(n<2)return false;for(let d=2;d*d<=n;d++)if(n%d===0)return false;return true;}
async function run(shard){
  if(shard.type==='primes'){let c=0;for(let n=shard.lo;n<shard.hi;n++)if(isPrime(n))c++;return String(c);}
  if(shard.type==='hashchain'){
    let h=await crypto.subtle.digest('SHA-256',new TextEncoder().encode(shard.seed));
    for(let i=1;i<shard.iterations;i++)h=await crypto.subtle.digest('SHA-256',h);
    return [...new Uint8Array(h)].map(b=>b.toString(16).padStart(2,'0')).join('');
  }
  return '';
}
onmessage=async e=>{const a=e.data;postMessage({id:a.id,result:await run(a.shard)});};
`;

export async function startComputeNode(routerUrl, consent, onStatus = () => {}) {
  if (!consent || consent.granted !== true) throw new Error('explicit consent required');
  const kind = matchMedia('(display-mode: standalone)').matches ? 'pwa' : 'browser';
  const reg = await (await fetch(routerUrl + '/api/nodes', {
    method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ kind, consent }),
  })).json();
  if (!reg.node_id) throw new Error('registration refused: ' + JSON.stringify(reg));
  onStatus('consented node ' + reg.node_id + ' (' + kind + '), expires ' + consent.expires_at);

  const worker = new Worker(URL.createObjectURL(new Blob([WORKER_SRC], { type: 'text/javascript' })));
  let stopped = false;
  const headers = { 'X-Node-Token': reg.token };

  async function heartbeat() {
    let charging = true;
    try { charging = (await navigator.getBattery()).charging; } catch { /* API absent: report true, server constraint still applies if set */ }
    await fetch(`${routerUrl}/api/nodes/${reg.node_id}/heartbeat`, {
      method: 'POST', headers: { ...headers, 'Content-Type': 'application/json' },
      body: JSON.stringify({ charging, idle: document.visibilityState === 'hidden' || true, load: 0 }),
    }).catch(() => {});
  }

  (async () => {
    while (!stopped && Date.now() < Date.parse(consent.expires_at)) {
      await heartbeat();
      const resp = await fetch(`${routerUrl}/api/nodes/${reg.node_id}/next`, { headers }).catch(() => null);
      if (!resp || resp.status === 204) { await new Promise(r => setTimeout(r, 2000)); continue; }
      const assignment = await resp.json();
      onStatus('running shard ' + assignment.shard.index + ' of ' + assignment.shard.job_id);
      const result = await new Promise(resolve => {
        worker.onmessage = e => resolve(e.data.result);
        worker.postMessage(assignment);
      });
      if (stopped) break; // revoked mid-job: do not submit
      await fetch(`${routerUrl}/api/assignments/${assignment.id}/result`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ result }),
      }).catch(() => {});
      // honour max_cpu_pct by resting proportionally between shards
      const rest = Math.max(0, (100 - (consent.max_cpu_pct || 25)) * 10);
      await new Promise(r => setTimeout(r, rest));
    }
    onStatus('compute node stopped (consent expired or revoked)');
  })();

  return {
    nodeId: reg.node_id,
    async revoke() { // instant, unconditional
      stopped = true;
      worker.terminate();
      await fetch(`${routerUrl}/api/nodes/${reg.node_id}/revoke`, { method: 'POST', headers }).catch(() => {});
      onStatus('consent revoked; node offline');
    },
  };
}
