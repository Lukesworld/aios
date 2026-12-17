// Cloudflare Worker edge node: receives dispatched assignments from the
// router, computes, returns the result. Register it once with the router
// (kind:"edge", endpoint:"https://<worker>/") under explicit, time-boxed
// consent. Free-tier isolates only — the router rejects any paid job.
function isPrime(n) { if (n < 2) return false; for (let d = 2; d * d <= n; d++) if (n % d === 0) return false; return true; }

async function run(shard) {
  if (shard.type === 'primes') { let c = 0; for (let n = shard.lo; n < shard.hi; n++) if (isPrime(n)) c++; return String(c); }
  if (shard.type === 'hashchain') {
    let h = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(shard.seed));
    for (let i = 1; i < shard.iterations; i++) h = await crypto.subtle.digest('SHA-256', h);
    return [...new Uint8Array(h)].map(b => b.toString(16).padStart(2, '0')).join('');
  }
  return '';
}

export default {
  async fetch(request) {
    if (request.method !== 'POST') return new Response('edge compute node', { status: 200 });
    const assignment = await request.json();
    return Response.json({ result: await run(assignment.shard) });
  },
};
