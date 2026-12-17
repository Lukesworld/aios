# AIOS Compute Router — consent-based, zero-spend prototype

We become the router: jobs are sharded and scheduled across four node tiers,
but **only ever onto nodes that explicitly consented**, and **only at zero
spend**. No consent, no work. No budget, no job. Both are hard gates in code,
not policy text.

## Tiers

| Tier | Client | Transport |
|---|---|---|
| browser | `compute-node.js` (Web Worker) | poll |
| pwa | same, standalone display-mode detected | poll |
| edge | `edge-node.js` Cloudflare Worker | router HTTP dispatch |
| oracle | `compute-router -mode agent` (Go binary) | poll |

## Consent model (the anti-cryptojacking contract)

- Registration without `consent.granted=true` → **403**. Consent must be
  time-boxed (`expires_at` in the future) or registration → 400.
- Consent scopes: allowed job types, max concurrent, max job seconds,
  max CPU %, charging-only, idle-only. Scheduler checks every condition
  plus heartbeat freshness (90s) before every assignment.
- Revoke is instant and unconditional: pending assignments cancelled,
  node never scheduled again. Browser client terminates its Worker first.
- Consent hash is written to the ledger at registration — proof of what
  was agreed, when, and until when.

## Zero spend

`budget_cents != 0` → 400. The router only routes to free capacity:
visitors' own consented browsers/PWAs, Cloudflare free-tier isolates,
Oracle Always Free. It is a router for compute, not a buyer of it.

## Scheduling & proof

- Jobs shard deterministically (`primes` range split, `hashchain` seed split).
- Node preference: oracle → edge → pwa → browser, then lowest load.
  Concurrency caps honoured; freed slots reschedule immediately.
- Every result is verified by deterministic recompute before acceptance.
  Wrong result → rejected, node struck (3 strikes = unschedulable),
  shard rescheduled. (Production: quorum/redundancy instead of recompute
  for expensive jobs; recompute is the honest prototype verifier.)
- Ledger: Ed25519-signed hash chain over `node_registered`,
  `consent_revoked`, `job_submitted`, `shard_assigned`, `shard_verified`,
  `shard_rejected`, `job_completed`. `GET /api/ledger/verify` re-checks
  the whole chain; tampering is detected (tested).

## Run

```sh
go build -o compute-router .
./compute-router -addr 127.0.0.1:8091                 # router
./compute-router -mode agent -kind oracle -consent-minutes 60
curl -X POST localhost:8091/api/jobs \
  -d '{"type":"primes","lo":0,"hi":100000,"shards":8,"budget_cents":0}'
curl localhost:8091/api/ledger/verify
```

Browser: visible opt-in UI calls `startComputeNode(url, consent)` from
`compute-node.js`; the returned `revoke()` is the stop button.

## Proven (17 Dec 2026)

- `go vet` clean, `go test` 7/7: no-consent 403 + job stays pending,
  zero-spend gate, end-to-end 4-shard job (primes<10000 sum=1229),
  wrong-result rejection, charging-only constraint + revoke cancellation,
  edge dispatch completion, expired consent 400, ledger tamper detection.
- Live smoke: router + oracle agent, 8 shards primes<100000 complete,
  results sum 9592 (correct), ledger 19 entries valid.

## UNVERIFIED / next

- Browser/PWA client not yet run in a real browser or integrated into
  newmanventures.io consent UI; edge Worker not deployed to Cloudflare;
  Oracle agent not run on Oracle (no instance authenticated).
- Ledger is in-memory in the prototype; persist to disk (aios-cloud
  pattern) before any real deployment. Node tokens are bearer — add
  Cloudflare Access / signed requests for production.
- No payments/rewards by design (zero spend); if contributors are ever
  compensated, that is a new, explicit decision — not a silent upgrade.
