# V8 isolates — verdict (30 Dec 2026)

| Option | Boundary | Heap cap | Timeout kill | Cost | Verdict |
|---|---|---|---|---|---|
| Node `vm` context | none (not a security mechanism) | no | sync only | zero deps | trusted templates only (`js/isolate_eval.mjs runVmTrusted`) |
| `worker_threads` | own V8 isolate+heap per thread | yes `resourceLimits` 256MB | terminate+respawn | zero deps, ~ms spawn | **ADOPTED** eval/curation pool (`js/worker_pool.mjs`) |
| `isolated-vm` native | true isolate in-process | yes | yes | native build every runner, maintenance risk | rejected: no measured need; model JS is data, not executed |
| Cloudflare Workers | V8 isolate at edge | platform | platform | deploy approval | delivery-layer design only, below |

## Cloudflare Workers delivery design (not deployed, no Workers AI/Neurons)

One Worker per subdomain (iframe doctrine): serves AIOS shell +
`delivery/` assets, cache API mirrors service-worker strategy
(cache-first shell, network-first ledger), isolates give per-request
sandboxing with ~0 cold start vs containers. State stays in
repo/Drive/shared-memory; Worker holds no secrets beyond scoped
read token, never model inference. Deploy = Fleet Admiral yes on
frozen payload, one approval card batched.

## Sizing

Runners 4 vCPU: Go pool CPU=4/IO=16, JS pool 4 isolates x 256MB
heap cap = 1GB worst case of 16GB, beside 14B model ~11GB.
Browser: web workers min(hardwareConcurrency,8), service worker
shell cache versioned `aios-*-gen0-v1`.
