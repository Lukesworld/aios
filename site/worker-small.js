// AIOS showcase worker. Assets live in KV namespace bound as DL, stored as
// base64 chunks: <key>-n = chunk count, <key>-0..n-1 = chunks.
// Optional <key>-gz = "1" means the decoded bytes are gzip (deploy-batch.py
// gzips new assets to fit one batched Cloudflare execute call).
async function getAsset(env, key) {
  const n = parseInt(await env.DL.get(key + '-n') || '0');
  if (!n) return null;
  let s = '';
  for (let i = 0; i < n; i++) s += await env.DL.get(key + '-' + i) || '';
  const bin = atob(s);
  let a = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) a[i] = bin.charCodeAt(i);
  if (await env.DL.get(key + '-gz')) {
    const ds = new DecompressionStream('gzip');
    a = new Uint8Array(await new Response(
      new Blob([a]).stream().pipeThrough(ds)).arrayBuffer());
  }
  return a;
}
export default { async fetch(req, env) {
  const u = new URL(req.url);
  // COOP/COEP: cross-origin isolation enables SharedArrayBuffer for the
  // Web Worker emulator framebuffer. Edge cache + compression via CF.
  const sec = { 'X-Content-Type-Options': 'nosniff', 'Referrer-Policy': 'no-referrer',
    'Cross-Origin-Opener-Policy': 'same-origin',
    'Cross-Origin-Embedder-Policy': 'require-corp',
    'Cross-Origin-Resource-Policy': 'same-origin' };
  const serve = async (key, type, cache, extra) => {
    const v = await getAsset(env, key);
    if (!v) return null;
    const range = req.headers.get('range');
    const digest = await crypto.subtle.digest('SHA-256', v);
    const hash = [...new Uint8Array(digest)].map(b=>b.toString(16).padStart(2,'0')).join('');
    const etag = '"sha256-' + hash + '"';
    if (u.searchParams.get('h') && hash.startsWith(u.searchParams.get('h')))
      cache = 'public,max-age=31536000,immutable'; // content-addressed URL
    if (req.headers.get('if-none-match') === etag)
      return new Response(null, { status: 304, headers: { ...sec, ETag: etag } });
    if (range) {
      const m = range.match(/^bytes=(\d*)-(\d*)$/);
      if (!m || (!m[1] && !m[2]))
        return new Response(null, { status: 416, headers: { ...sec, 'Content-Range': 'bytes */' + v.length } });
      if (m) {
        let start, end;
        if (!m[1]) { const n = parseInt(m[2]); start = Math.max(0, v.length - n); end = v.length - 1; } // suffix
        else { start = parseInt(m[1]); end = m[2] ? Math.min(parseInt(m[2]), v.length - 1) : v.length - 1; }
        if (start > end || start >= v.length)
          return new Response(null, { status: 416, headers: { ...sec, 'Content-Range': 'bytes */' + v.length } });
        if (start <= end) return new Response(v.subarray(start, end + 1), {
          status: 206, headers: { ...sec, 'Content-Type': type, 'Cache-Control': cache,
            ETag: etag, 'Accept-Ranges': 'bytes',
            'Content-Range': `bytes ${start}-${end}/${v.length}`, ...(extra || {}) } });
      }
    }
    return new Response(v, { headers: { ...sec, 'Content-Type': type,
      'Cache-Control': cache, ETag: etag, 'Accept-Ranges': 'bytes', ...(extra || {}) } });
  };
  if (u.pathname === '/' || u.pathname === '/aios' || u.pathname === '/index.html') {
    const r = await serve('html', 'text/html; charset=utf-8', 'no-cache');
    if (r) return r;
  }
  if (u.pathname === '/api/shard' && req.method === 'POST') {
    // Free Cloudflare offload: bounded deterministic shard (<8ms CPU target).
    let b; try { b = await req.json(); } catch { return Response.json({error:'json'}, {status:400}); }
    const lo=Math.max(0,Math.floor(b.lo||0)), hi=Math.min(lo+200000,Math.floor(b.hi||0));
    if (b.type==='primes' && hi>lo) { let c=0; const sieve=new Uint8Array(hi); sieve.fill(1,2);
      for(let n=2;n*n<hi;n++) if(sieve[n]) for(let m=n*n;m<hi;m+=n) sieve[m]=0;
      for(let n=lo;n<hi;n++) c+=sieve[n];
      return Response.json({ok:true,type:'primes',lo,hi,result:c,tier:'cloudflare-worker-free'}); }
    if (b.type==='hash' && typeof b.data==='string' && b.data.length<=65536) {
      const d=await crypto.subtle.digest('SHA-256',new TextEncoder().encode(b.data));
      return Response.json({ok:true,type:'hash',result:[...new Uint8Array(d)].map(x=>x.toString(16).padStart(2,'0')).join(''),tier:'cloudflare-worker-free'}); }
    return Response.json({error:'type primes|hash, bounded'}, {status:400});
  }
  if (u.pathname === '/api/ai' && req.method === 'POST') {
    // Workers AI dynamic burst brain; free 10k neurons/day. No Google credits.
    if (!env.AI) return Response.json({error:'AI binding absent'}, {status:503});
    let b; try { b = await req.json(); } catch { return Response.json({error:'json'}, {status:400}); }
    const prompt=String(b.prompt||'').slice(0,4000); if(!prompt) return Response.json({error:'prompt'}, {status:400});
    const r=await env.AI.run('@cf/openai/gpt-oss-20b',{messages:[{role:'user',content:prompt}],max_tokens:512});
    return Response.json({ok:true,tier:'cloudflare-workers-ai-free',result:r});
  }
  if (u.pathname === '/api/power' || u.pathname === '/api/health') {
    return new Response(JSON.stringify({ ok: true, aios: 'full', keyboard: 'guest-inside-framebuffer', build: 'v20',
      floatingAI: false, terminal: 'unified guest-console/host xterm-grade, one session', llm:{model:'HuggingFaceTB/SmolLM2-135M-Instruct',params:'135M',license:'Apache-2.0',tier:'host/WASM brain beside 256MiB guest, lazy download ~112-137MB cached',command:'llm install | llm ask <prompt>',revision:'12fd25f77366fa6b3b4b768ec3050bf629380bac',onnx_q4f16_sha256:'9358cd4ce037c304621f8c194a525607ae7c5ea73239fcae4c21bd02f2e34ff7'},
      architecture: 'renderer-on-domain, everything-else-Colab, terminal loop',
      renderer: 'domain: canvas/WebGPU/vGPU2 display, input, terminal, keyboard, PWA cache, local state, verify/stage',
      compute: { cloudflare: 'FREE offload: /api/shard deterministic bounded shards + /api/ai Workers AI dynamic burst (10k neurons/day, 128MB isolate cap, no Google credits)', browser:'interactive VM compute 256MiB guest', offload:{shard:'/api/shard',ai:'/api/ai'},
        colab: 'everything heavy: train/build/render-offline/data, ~12GB+T4, one Google login, interactive notebook only',
        oracle: 'dropped' },
      jobs: ['model','os','kernel','package','app','state','render','artifact'],
      boundary: 'Colab interactive-only: no server/hosting/SSH/remote-control/keepalive; work+results transfer, RAM/GPU do not',
      ram: 'Colab ~12GB burst when user-authorised; Cloudflare isolate 128MB hard cap' }),
      { headers: { ...sec, 'Content-Type': 'application/json', 'Cache-Control': 'no-store' } });
  }
  if (u.pathname === '/download') {
    const r = await serve('aios.zip', 'application/zip', 'public,max-age=0,must-revalidate',
      { 'Content-Disposition': 'attachment; filename="aios-computer-and-os.zip"' });
    if (r) return r;
    // KV zip absent (2.5MB exceeds one-execute argv cap; CF fetch of
    // muse.ai/Drive file URLs 403s): serve the public Drive copy.
    return Response.redirect('https://drive.usercontent.google.com/download?id=1KPA-bpe1vgV394k_Nqe6qNezoYDwI2J2&export=download&confirm=t', 302);
  }
  if (u.pathname === '/aios.iso') {
    const r = await serve('aios.iso', 'application/octet-stream', 'public,max-age=0,must-revalidate',
      { 'Content-Disposition': 'attachment; filename="aios.iso"' });
    if (r) return r;
    return new Response('AIOS ISO not published yet — use /download (zip) or GitHub.',
      { status: 404, headers: sec });
  }
  // Browser demo: our vcomputer JS port + AIOS guest image + seed state disk.
  if (u.pathname === '/manifest.webmanifest') {
    const r = await serve('manifest.webmanifest', 'application/manifest+json', 'public,max-age=300');
    if (r) return r;
  }
  if (u.pathname === '/icon-192.png' || u.pathname === '/icon-512.png') {
    const r = await serve(u.pathname.slice(1), 'image/png', 'public,max-age=86400');
    if (r) return r;
  }
  if (u.pathname === '/sw.js') {
    const r = await serve('sw.js', 'text/javascript; charset=utf-8', 'no-cache',
      { 'Service-Worker-Allowed': '/' });
    if (r) return r;
  }
  if (u.pathname === '/vcomputer-wasm.js' || u.pathname === '/snapshot.js' || u.pathname === '/aios-terminal.js' || u.pathname === '/aios-keyboard.js' || u.pathname === '/vgpu2.js' || u.pathname === '/vm-worker.js' || u.pathname === '/asset-manifest.json') {
    const r = await serve(u.pathname.slice(1), u.pathname.endsWith('.json') ? 'application/json' : 'text/javascript; charset=utf-8', 'public,max-age=0,must-revalidate');
    if (r) return r;
  }
  if (u.pathname === '/vcomputer.wasm') {
    const r = await serve('vcomputer.wasm', 'application/wasm', 'public,max-age=0,must-revalidate');
    if (r) return r;
  }
  if (u.pathname === '/fb-ready.webp') {
    const r = await serve('fb-ready.webp', 'image/webp', 'public,max-age=86400');
    if (r) return r;
  }
  if (u.pathname === '/snapshot.bin.gz') {
    // Stored raw (no -gz flag): body must stay gzip for DecompressionStream.
    const r = await serve('snapshot.bin.gz', 'application/gzip', 'public,max-age=0,must-revalidate');
    if (r) return r;
  }
  if (u.pathname === '/vcomputer.js') {
    const r = await serve('vcomputer.js', 'text/javascript; charset=utf-8', 'public,max-age=0,must-revalidate');
    if (r) return r;
  }
  if (u.pathname === '/guest.img') {
    const r = await serve('guest.img', 'application/octet-stream', 'public,max-age=0,must-revalidate');
    if (r) return r;
  }
  if (u.pathname === '/state.img') {
    // Seed only; the live state disk is kept locally in IndexedDB/OPFS.
    const r = await serve('state.img', 'application/octet-stream', 'public,max-age=300');
    if (r) return r;
  }
  const m = u.pathname.match(/^\/img\/(desktop|ai|qpu)\.jpg$/);
  if (m) {
    const r = await serve('img-' + m[1], 'image/jpeg', 'public,max-age=86400');
    if (r) return r;
  }
  return new Response('Not found', { status: 404, headers: sec });
} };
