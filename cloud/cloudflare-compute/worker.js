// AIOS on Cloudflare — primary compute at edge, browser = viewport/input/cache.
// One Durable Object per session holds the WASM vcomputer in memory.
// DO free tier: 30s CPU per WS message/alarm, 13,000 GB-s/day duration
// (128MB billed) = ~28h object-time/day, 100k req/day (WS msgs 20:1).
import wasmModule from './vcomputer-edge.wasm';

const SLICE = 5_000_000;          // ~150ms at 33 MIPS
const TICK_BUDGET_MS = 20_000;    // stay under 30s CPU/message
export class AiosSession {
  constructor(ctx, env) { this.ctx = ctx; this.env = env; this.m = null; this.running = false; }
  async machine() {
    if (this.m) return this.m;
    const instance = await WebAssembly.instantiate(wasmModule, {});
    const ex = instance.exports, mem = () => new Uint8Array(ex.memory.buffer);
    ex.vc_init(800, 600);
    const guest = new Uint8Array(await (await this.env.ASSETS.fetch('https://assets/guest.img')).arrayBuffer());
    // Checkpoint v1 = persisted disk only. CPU/device state has no export in
    // vcomputer.c, so restore = cold-boot guest on saved disk (honest limit).
    const ckpt = await this.ctx.storage.get('checkpoint-v1');
    const disk = ckpt ? new Uint8Array(ckpt.disk)
      : new Uint8Array(await (await this.env.ASSETS.fetch('https://assets/state.img')).arrayBuffer());
    mem().set(disk.subarray(0, ex.vc_disk_cap()), ex.vc_disk_ptr());
    ex.vc_set_disk_len(Math.min(disk.length, ex.vc_disk_cap()));
    mem().set(guest, ex.vc_ram_ptr() + 0x7c00);
    this.m = { ex, mem, prevFb: null };
    return this.m;
  }
  fbDiff(m) { // 32x32 tiles, send only changed (vgpu2 retained-tile model)
    const { ex, mem } = m, W = 800, H = 600, T = 32;
    const fb = mem().subarray(ex.vc_fb_ptr(), ex.vc_fb_ptr() + W * H * 4);
    const tiles = [];
    for (let ty = 0; ty < H / T; ty++) for (let tx = 0; tx < W / T; tx++) {
      let changed = !m.prevFb;
      if (!changed) outer: for (let y = 0; y < T; y++) {
        const o = ((ty * T + y) * W + tx * T) * 4;
        for (let i = 0; i < T * 4; i++) if (fb[o + i] !== m.prevFb[o + i]) { changed = true; break outer; }
      }
      if (changed) { // include tile pixels (rows concatenated, base64)
        const px = new Uint8Array(T * T * 4);
        for (let y = 0; y < T; y++) px.set(fb.subarray(((ty*T+y)*W+tx*T)*4, ((ty*T+y)*W+tx*T+T)*4), y*T*4);
        let bin = ''; for (let i = 0; i < px.length; i += 8192) bin += String.fromCharCode(...px.subarray(i, i+8192));
        tiles.push({ x: tx, y: ty, px: btoa(bin) });
      }
    }
    m.prevFb = fb.slice();
    return tiles; // payload extraction omitted in prototype; tiles -> binary WS frames
  }
  async runLoop(ws) {
    if (this.running) return; this.running = true;
    const m = await this.machine(), t0 = Date.now();
    while (Date.now() - t0 < TICK_BUDGET_MS) {
      m.ex.vc_run(SLICE);
      const tiles = this.fbDiff(m);
      if (tiles.length) ws.send(JSON.stringify({ type: 'tiles', tiles, insns: m.ex.vc_insns_lo() }));
      await new Promise(r => setTimeout(r, 0)); // yield: input messages interleave
    }
    this.running = false;
    await this.ctx.storage.setAlarm(Date.now() + 60_000); // idle checkpoint
    ws.send(JSON.stringify({ type: 'tick-done' })); // client sends next tick (resets 30s CPU)
  }
  async fetch(req) {
    if (req.headers.get('Upgrade') !== 'websocket') return new Response('aios session', { status: 200 });
    const [client, server] = Object.values(new WebSocketPair());
    this.ctx.acceptWebSocket(server);
    return new Response(null, { status: 101, webSocket: client });
  }
  async webSocketMessage(ws, msg) {
    const m = await this.machine(), d = JSON.parse(msg);
    if (d.type === 'key') m.ex.vc_push_key(d.scancode & 255);
    if (d.type === 'mouse') for (const b of d.bytes) m.ex.vc_push_mouse(b & 255);
    if (d.type === 'serial') for (const c of d.data) m.ex.vc_push_serial(c.charCodeAt(0) & 255);
    if (d.type === 'tick' || d.type === 'key' || d.type === 'mouse') await this.runLoop(ws);
  }
  async alarm() { // checkpoint on idle, same key machine() restores from
    const m = await this.machine();
    await this.ctx.storage.put('checkpoint-v1', { version: 1, savedAt: Date.now(),
      disk: m.mem().slice(m.ex.vc_disk_ptr(), m.ex.vc_disk_ptr() + m.ex.vc_disk_len()) });
  }
}
export default {
  async fetch(req, env) {
    const url = new URL(req.url);
    if (url.pathname === '/session') {
      const sid = url.searchParams.get('id');
      if (!sid || !/^[A-Za-z0-9_-]{8,128}$/.test(sid))
        return new Response('session id required (8-128 chars, no shared default)', { status: 400 });
      const id = env.AIOS_SESSION.idFromName(sid);
      return env.AIOS_SESSION.get(id).fetch(req);
    }
    if (url.pathname === '/shard' && req.method === 'POST') { // deterministic edge shard, <=8ms CPU
      const { type, lo, hi } = await req.json();
      if (type === 'primes') { let c = 0; for (let n = lo; n < hi; n++) { let p = n >= 2; for (let d = 2; d * d <= n; d++) if (n % d === 0) { p = false; break; } if (p) c++; } return Response.json({ result: c }); }
    }
    if (url.pathname === '/ai' && req.method === 'POST') { // Workers AI burst brain, 10k neurons/day free
      const { prompt } = await req.json();
      return Response.json(await env.AI.run('@cf/openai/gpt-oss-20b', { prompt }));
    }
    return env.ASSETS.fetch(req);
  },
  async queue(batch, env) { // background shards/training steps, 10k ops/day free
    for (const msg of batch.messages) { /* run shard, write result D1, ack */ msg.ack(); }
  },
};
