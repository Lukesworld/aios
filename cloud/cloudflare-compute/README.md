# AIOS compute on Cloudflare (zero-spend) — 17 Dec 2026
Ben directed: shift compute to Cloudflare. Browser = viewport/input/cache only.

## Verdict
Feasible as PRIMARY compute for one/few sessions on free tier — via Durable
Objects, not plain Workers. Plain Worker = 10ms CPU/invocation (VM slice
~100-300k insns, instantiate+checkpoint kills it). DO = 30s CPU per
WebSocket message/alarm (official limits, updated 2026-11-13), instance
held in memory, no per-slice checkpoint.

## Free-tier budget (official docs, checked 17 Dec 2026)
- Workers: 100k req/day, 10ms CPU/invocation, 128MB isolate, 50 subrequests
- Durable Objects (SQLite): 100k req/day (WS incoming msgs 20:1, outgoing
  free), duration 13,000 GB-s/day billed at 128MB = ~101,500s = 28.2h
  object-time/day, 5GB storage total, 30s CPU/message, hibernation free
- Queues: 10,000 ops/day, 128KB msg, 24h retention
- Workflows: 3,000 steps/day, 10ms CPU/step, shared 100k req
- Workers AI: 10,000 neurons/day (~4,500 gpt-oss-20b req measured earlier)
- D1: 5M rows read + 100k written/day, 5GB. KV: 100k read/1k write/day, 1GB
- R2: 10GB-mo, 1M Class A + 10M Class B/mo, egress free (NOT yet enabled)

## Math
- One DO session running continuously 24h = 86,400s x 0.128GB =
  11,059 GB-s < 13,000 free. One always-on AIOS fits; two do not.
- Client tick every ~20s (resets 30s CPU): 4,320 ticks/day; WS msgs 20:1
  = 216 billed req/day. Input msgs same ratio. Quota not binding.
- VM at ~33 MIPS edge: boot READY 170M insns ~5.2s. Interactive GUI:
  slice 5M insns/150ms, tile-diff frames over WS. Latency = RTT + slice;
  cursor overlay stays browser-side for zero-lag pointer.
- Checkpoint (hibernation/eviction): sparse linear-memory gzip 965KiB,
  restore 236ms local. Store DO SQLite (965KiB << 5GB) or R2. Rows
  written: 1 blob write/checkpoint, trivial vs 100k/day. Checkpoint on
  idle alarm only, never per slice.

## Split
- DO AiosSession: WASM vcomputer (edge build), WS input, tile-diff out,
  checkpoint/restore, alarm self-train slices when idle
- Worker fetch: routing, /shard deterministic <=8ms shards, static assets
- Queues: background shards, training steps, ledger verify (10k ops/day)
- Workflows: multi-step durable jobs (builds, training legs) 3k steps/day
- Workers AI: burst brain only, local ai-core stays in guest
- D1: registry/ledger/sessions. KV: config/flags (1k writes/day cap).
  R2: ISOs/weights/checkpoints (needs Ben enable, payment method check)
- Browser/PWA: canvas viewport, touch/trackpad, cursor overlay, SW cache,
  IndexedDB last-frame + offline fallback local WASM (existing build)

## Proven locally (receipts)
- vcomputer-edge.wasm 262,887B sha256 in report; DISK_CAP 16->4MiB,
  SERIAL 4->1MiB, linear memory 128->80MiB (fits 128MB isolate + JS)
- Node: READY 170M insns 5,183ms 32.8 MIPS contended VM; fb 476,566/
  480,000 nonzero; checkpoint 157 pages gzip 965KiB; restore 236ms;
  two restores +5M insns framebuffer byte-identical (deterministic)
- RAM 64->32MiB / FB 800x600 variant REFUTED: guest did not boot
  (serial dead, fb blank at 400M insns). Keep RAM64/FB1280 arrays.
- worker.js node --check OK. NOT deployed. DO runtime behaviour
  (hibernation eviction, CPU accounting, WS throughput) UNVERIFIED
  until live deploy test.

## Deploy plan (needs Ben go; zero spend, hard caps)
1. wrangler deploy aios-edge (DO migration v1, AI, Queue, D1, assets
   guest/state/edge-wasm) — Route B token: 1 approval card total.
   Chunked execute fallback: worker+wasm+guest+state ~1.9MB base64
   ~17 executes = 17 cards. Recommend wrangler route.
2. R2 enable = Ben dashboard action (separate, optional phase 2).
3. Route aios.newmanventures.io/session -> DO; apex page adds
   "Cloud compute" mode, local WASM remains offline fallback.
4. Live verify: boot READY in DO, tick loop, tile frames, checkpoint
   hibernate/restore, duration/CPU metrics vs free caps, kill switch
   if caps approach (spending limit / route disable).
