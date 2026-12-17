# AIOS self-powering loop — machine within a machine (17 Dec 2026)

Ben's architecture: small local kernel reaches out and routes external power
back into itself. No Oracle needed.

## Split
- Browser/PWA: viewport, touch/trackpad, cursor overlay, SW cache, offline WASM fallback
- Cloudflare Durable Object: always-on AIOS session (30s CPU/msg, ~28.2 object-h/day free = one 24h session)
- Cloudflare Workers: deterministic shards (<=8ms, 100k req/day pooled, 100 scripts)
- Workers AI: burst brain (10k neurons/day free)
- Colab: heavy GPU power under user's own Google account — user sign-in + user run ONLY.
  No keepalive, no unattended server, no multi-account, no disconnect bypass.
  ~12h max session; checkpoint/resume (every 250 steps, Drive) is the design.
- Return path: weights_int8.bin (AIC3) + progress.json -> verifyReturn (magic/cfg/sha/step)
  -> power ledger (hash-chained) -> AIC3 C reader embeds weights in AIOS.

## Files
- colab-bridge.js — router, job manifest (consent-gated), verifyReturn, PowerLedger, UI mount
- power.html — standalone power panel
- aic3.c / aic3.h — AIC3 reader + incremental KV-cache inference (tied head, GELU, causal SDPA)
- gen_aic3.py — deterministic pure-Python AIC3 fixture writer (real weights: ai-core-colab/train_colab.py)
- tests/test_bridge.mjs, tests/test_aic3.c, tests/browser-harness.html, tests/power-panel.png

## PROVEN (local receipts, 17 Dec 2026)
- C: cc -O2 build exit 0; fixture 91,354B sha256 204558dd…c3 (90,752 params, d64/L2);
  load ok, greedy generate 55B deterministic x2 checksum 3176126812, truncated file refused. PASS
- Node: routing split (session->DO, shard->Worker, ai->WorkersAI, render->browser, train->Colab),
  manifest consent gate (rejects without userConsent; keepalive/unattended/multiAccount=false),
  verifyReturn ok + sha-mismatch/non-AIC3/step0 refused, ledger chain + tamper detected. PASS
- Local browser (headless Chrome, localhost): panel mounted, manifest created via click path,
  Colab button enabled only after manifest, weights return ok=true, ledger ok, RESULT PASS.
  Screenshot tests/power-panel.png 110,343B sha256 d3d1f78c…25
- OS currency verified by hash: guest.img 495,552B 2e126bad… (v2 15 apps), vcomputer.wasm
  133,743B 2569dc3e…, ai-presence.js 1a53eea2…, vgpu2.js 33ebf40a…, manifest bde960c6…,
  sw.js 34e3fac9… (aios-v6 PWA), maximized vcomputer-max.wasm 2031a387… (local, not live),
  Linux nested ISO 20,871,168B 252350d3… (local/QEMU, not live).
  Stale QPU/JS copy in aios-site/index.html FIXED locally (grep qpu = 0 hits;
  index now 33,946B sha256 f658ace2…); live site still has old copy until deploy.
  Note: ai-os/build/aios-v2.iso sha256 now d9583cff… (2,721,792B), differs from earlier
  recorded 853391be… — rebuilt since; guest.img hash is the live-proven one.

## UNVERIFIED
- Colab actual sign-in/run/training: BEN GATE, not attempted, not faked.
  Package ready: ai-os/ai-core-colab (10m then 30m, Drive checkpoint/resume).
- DO live runtime (hibernation/CPU accounting/WS throughput), Workers AI/shard live in loop,
  phone touch/PWA/avatar, AIC3 reader inside guest kernel (host-proven; guest embed = next build,
  needs allocator/snprintf shims), maximized WASM + Linux nested live on domain.

## Deploy (Ben go; zero spend)
- Wrangler route: 1 approval card total (DO worker + assets incl. power panel/bridge +
  updated index.html). GitHub push-to-deploy route: 0 cards after Ben GitHub sign-in.
- Chunked-execute fallback: ~17+ cards — not recommended.
- Colab: 0 cards — Ben opens notebook, signs in, runs cells, returns weights file.
- R2 enable: separate optional Ben dashboard action.

## CLI-FIRST correction (Ben, 17 Dec 2026 ~17:07 AWST)
Browser interface dropped (site panel removed, index panel refs=0). Terminal
CLI is the product; browser only as Google's unavoidable auth surface.
One user action: single Google login. AI Q-policy drives the CLI.
Commands: login / boot [10m|30m] --consent / running / monitor / import /
status / decide / train-policy / ledger / doctor. Wrapper: ./aios-power
PROVEN local end-to-end (simulated return, isolated state): login text,
boot without consent refused exit 3, boot --consent -> policy colab ->
manifest job-1cdc263139a37f77 -> XYZ flow -> running -> monitor step 3400
-> import AIC3 91,354B sha 204558dd… -> POWERED, ledger 9 entries verify ok.
Policy eval: 63.3% optimal, mean log-regret 0.019 (simulation; state aliasing
plateau, honest). Colab actual login/run still BEN GATE, not faked.
Deploy approvals unchanged: wrangler 1 card / GitHub 0 after sign-in /
Colab 0 cards. Nothing deployed/logged in/spent.

## Terminal + packages + sequence (17 Dec 2026)
Sequence: 1 optimize computer, 2 hop on domain computer, 3 Colab model flow.
- Integrated terminal (aios-site/aios-terminal.js, xterm.js-quality vendored
  offline equivalent: ANSI, scrollback, Tab completion, Ctrl+L/C, history,
  copy-on-select, touch chips): help/status/power/colab/model/ledger/cli/
  pkg/boot/serial/clear; AIOSAgent.terminal(cmd) parity; serial -> guest COM1.
  Real xterm.js swap-in possible later; command engine identical.
- Signed packages (aios-pkg.mjs): pkg list/installed/install/update/remove/
  verify/rollback; Ed25519 registry + sha256 payloads, cache + rollback,
  tampered/unsigned REFUSED (tested), data only — no execution path.
  Seed registry signing key ephemeral/discarded; future releases need
  Ben-held signing key.
- aios-power train-plan prints optimized Colab plan/estimates.
- Local receipts: terminal tests PASS, pkg install/update/rollback/remove/
  tamper-refusal PASS, local serve index+terminal 200. Live domain 200 but
  terminal NOT deployed yet — deploy gate: wrangler 1 approval card.
