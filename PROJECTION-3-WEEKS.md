# AIOS — comparables and 3-week projection

Prepared 17 Dec 2026 AWST for Ben Luke Psaila. Question: is there
anything in the world that compares to what was achieved in ~1 hour,
and what is the projection over the next three weeks at a sustainable
pace (not 1-hour sprint extrapolation)?

Labels: **PROVEN** = local receipt (hash/log/screenshot/test);
**SOURCE-CLAIM** = comparable project's own reporting, web-checked
17 Dec 2026, not independently re-measured; **INFERENCE** = assessment;
**PROJECTION** = estimate with stated assumptions. No hype.

## Executive answer

**Capability: no, AIOS does not compare — yet. Combination and speed:
yes, genuinely unusual. Three weeks done right does not make it
SerenityOS; it makes it a real, surviving, independently reproducible
system with three world-notable claims nobody else in the set can make
together.**

- As an OS/emulator/AI individually, every named comparable is deeper:
  vibeOS 259k lines Rust in 4 days with TLS 1.3/SSH/SMP; Ginux 139k
  lines in 11 days booting Rocky Linux 10 + systemd; SerenityOS since
  2018 with own browser engine; Redox since 2015 microkernel;
  TempleOS ~100k lines solo over a decade, self-hosting compiler;
  Bochs/PCem/86Box decades of chip-accurate emulation; ringzero
  2–4B-param LLM in ring 0; llm.asm 35B MoE bare metal at ~150 tok/s
  claimed. AIOS stack is ~8,300 dense lines total. (SOURCE-CLAIM for
  comparables; PROVEN local count.)
- The bundle is the differentiator (INFERENCE, search-bounded): own
  x86 emulator (27 devices) booting own OS (GUI/net/FS/crypto/
  scheduler/ELF/games/QPU simulator) + own-trained AI (2.17M int8
  weights, no downloaded model) embedded + in-OS self-training with
  persisted weights + hash-chained ledger as OS memory + AI-to-AI ISO
  handoff protocol, built ~1 hour wall-clock by Ben directing
  Muse + Gemini + Codex. No comparable found doing all of that.
  Each piece exists elsewhere; the stack ownership does not.
- Speed caveat, stated plainly: 8,300 lines in an hour is not
  200k lines in a day. The first hour harvested the easy 80% of every
  subsystem (boot, draw, ping, answer). The remaining 20% — preemption
  correctness, TLS certificate validation, USB enumeration, SMP races,
  real-hardware quirks — is where OS projects spend years. Projection
  below assumes sustainable pace: Ben direction sessions + agent
  sprints within weekly quota (22% used at 17 Dec, reset 22 Dec),
  VM 1.5 CPU / 7.8 GiB RAM / no GPU / no KVM, RAM already tight
  (172–346 MiB available readings 17 Dec). PROVEN constraints.

## Where AIOS actually stands (PROVEN receipts, 17 Dec 2026)

- VComputer: own x86 emulator, Python stdlib, 1,552 lines, 27 virtual
  devices, boots AIOS through 16-bit → protected → long mode → ATA/
  LedgerFS → ai-core load → PCI → e1000 → DHCP on own virtual LAN.
  19/19 device tests. ~90–140k insns/s: GUI draw takes minutes.
  Correctness proven, speed is the wall.
- AIOS v1 ISO 284,672 B, v2 ISO 542,720 B (sprint snapshot);
  1280×1024 glass GUI, own e1000/ARP/IP/ICMP/UDP/DHCP/TCP/HTTP,
  LedgerFS-lite persistence across reboot, themes, browser via
  labelled proxy, direct DNS failing in sandbox, real hardware
  UNVERIFIED, UEFI absent.
- Capability pack host-proven: ChaCha20-Poly1305/HMAC/HKDF 21/21
  official vectors, HTTP server 14/14, scheduler/syscalls/Ring3 ELF
  loader 15/15 (in-QEMU Ring3 UNVERIFIED), games snake/calc/paint/
  synth 55/55, QPU 20-qubit bench (0.94 shots/s, 16 MiB — simulation
  wall measured).
- AI: v1 87,680 params loss 4.85→0.17; v2 int8 weights 2,176,984 B
  (~2.17M params class), float 8.7 MB, own corpus, no pretrained
  weights, no personal data. In-OS self-training MLP loss
  3.039→2.101/20k steps persisted. AI does not control the OS.
- Ledger/handoff: hash-chained entries, HANDOFF.json, host API/
  snapshots/auto-restart proven incl. kill -9. Gemini handoff cycle
  not yet completed (device verification pending).

## Comparables (SOURCE-CLAIM, web-verified 17 Dec 2026)

| Project | Scale/time | Deeper than AIOS at | AIOS bundle piece it lacks |
|---|---|---|---|
| vibeOS | 259k lines Rust, 4 days, Claude agents, 42 programs, 10.8 MiB image | SMP preemptive scheduler, VM W^X, CoW FS, TLS 1.3 + X.509, SSH server, compositor, ~1,150 tests | Own-trained/self-training AI (ships API coding agent), QPU, ledger handoff, own emulator. QEMU-virt only, no real HW |
| Ginux | 139k lines, 11 days, Codex, ~$8k API reported | Linux ABI 82/375 syscalls complete, boots Rocky 10 systemd, UEFI, OCI domains | GUI, in-OS AI, QPU, ledger, emulator. QEMU-only, no audit |
| SerenityOS | 2018–, community C++ monorepo | Preemptive kernel, POSIX, own browser/JS/Wasm (Ladybird), TLS, IDE, 300+ ports, 3 archs | AI/QPU/ledger/emulator bundle |
| Redox | 2015–, Rust microkernel, 0.9.0 | Driver isolation, relibc/POSIX, RedoxFS CoW, Orbital GUI, package manager, real-HW testing | Same bundle |
| TempleOS | ~100–120k lines HolyC, solo ~decade | Own language + self-hosting JIT compiler, recompiles itself in seconds, games, RedSea FS | Network (deliberately none), modern GUI, AI, QPU. Ring-0 everything |
| Bochs | Decades, accuracy-first | Full IA-32/x86-64 instruction fidelity, debugger, device breadth | It is only an emulator; no OS/AI/ledger. Slow by design |
| PCem / 86Box | Decades; PCem v17 2020, 86Box active fork v6.0 | Chip-level accuracy, hundreds of machines, dynamic recompiler, runs DOS→XP-era guests | Emulator only; accuracy target is vintage hardware, not own-OS hosting |
| ringzero | Nov–Dec 2026, Rust + llm.asm engine | Qwen3.5 2B/4B + 0.6B embedder in ring 0, semantic memory, HTTPS, desktop, evals 88–93% claimed, 6–8 GB guest | Own-trained weights (theirs pretrained/fine-tuned Qwen), in-OS self-training, QPU, tiny size, emulator |
| llm.asm | Nov–Dec 2026, pure NASM | 24 KB bare-metal OS running Qwen3-0.6B; flagship Qwen4-35B-A3B on RTX 3090 ~149 tok/s claimed, GPU bring-up from cold silicon, Tiny C hot-reload | General OS breadth (GUI/FS/net), own-trained model, QPU, ledger. Needs 614 MB–22 GB weights/VRAM |
| ChimaeraOS | Multi-year, pre-v1.0, freestanding C | Qwen2 0.5–2.5B in-kernel, LoRA continuous learning, spiking-NN perception, privacy broker — all SOURCE-CLAIM, no public artefact found | Proven bootable ISO + receipts today |
| Cifyr | Dec 2026, teaching OS ISO | OpenQASM 3 statevector simulator in-kernel, multi-user, job queue/quotas/audit | GUI, AI, self-training, ledger handoff, emulator |

Honest ranking (INFERENCE): capability bottom tier of this set;
combination top tier; build speed top tier with size caveat;
proof rigour above hobby median, below vibeOS; model power last by
orders of magnitude, model provenance first (only own-trained).

## Projection assumptions (PROJECTION)

- Pace: daily directed sprints, not 24/7. Agent quota is the binding
  constraint alongside Ben's direction time; Gemini/Codex share load.
  Assume ~4–6 effective build-verify hours/day of agent work.
- LOC growth is sublinear: integration, testing and debugging eat
  the sprint rate. Expect +6k–12k retained lines/week early, falling
  as correctness work dominates. Three-week total: **~25k–40k lines**
  (from 8.3k), not 500k. vibeOS-scale (259k) is not reachable in
  3 weeks on this quota and should not be the target; density and
  receipts beat raw lines.
- AI training compute: VM 1.5 CPU, no GPU. CPU training of a
  transformer is ~100–1000× slower than a T4. Feasible on VM alone:
  5–15M params, byte/BPE-lite, ctx 256–512, days of background
  training, loss-limited by corpus quality not just size.
  Colab free tier (T4 16 GB, sessions ≤12 h, dynamic limits,
  SOURCE-CLAIM): 30–80M params from scratch in repeated checkpointed
  sessions is realistic (10M-param TinyShakespeare-class runs take
  30–45 min on T4); 100M+ from scratch is slow and quota-fragile.
  Kaggle ~30 GPU-h/week is the steadier free option. Either needs
  Ben's account approval and checkpoint-to-Drive discipline.
  Inference ceiling in-OS: int8 weights must fit guest RAM and
  decode at usable speed on emulated/real CPU — 10–30M params int8
  (10–30 MB) is the sweet spot; 100M+ makes ISO/RAM/boot painful
  and decode seconds-per-token in VComputer.
- VComputer speed: Python decode-cache + block caching realistically
  3–10× (~0.5–1.5M insns/s); a C core interpreter 20–100×
  (~2–10M insns/s); dynamic translation (Bochs/PCem-class) is a
  multi-month project, not 3 weeks. Target: GUI desktop usable in
  own emulator by week 3, not QEMU parity.

## Week-by-week milestones

### Week 1 (18–24 Dec 2026) — make it real and reproducible
- Integrate capability pack into v2 ISO with QEMU receipts: scheduler
  preemption, Ring3 ELF + syscalls proven in-guest, httpd serving
  status/ledger (self-serving tier 1), crypto in ledger sealing,
  games in dock, QPU capped 16q in-OS.
- Embed ai-core-v2 int8 in ISO; boot log shows v2 weights + answer
  transcript. Eval suite 20 questions v1 vs v2 published in ledger.
- TLS 1.3 client (X25519 + ChaCha20-Poly1305 + X.509 validation)
  against real sites; direct DNS fixed outside sandbox proxy.
- UEFI boot (GOP framebuffer, ESP image) alongside BIOS ISO.
- Public reproducible build: repo, build script, hashes, CI boot
  test. **Mortality defence #1** — most hobby OSes die unpublished
  (OSDev: 112/213 disappeared 2004–06; 58/175 active 2018).
- Gemini handoff cycle completed: rebuild, boot, verify, seal, return.
- LOC ~15k–20k. AI: v3 training started (VM background or Colab).

### Week 2 (25–31 Dec 2026) — depth where it counts
- SMP bring-up (AP startup, per-CPU run queues; expect race-debug
  days — this is the classic schedule killer, budget for it).
- USB: xHCI/UHCI enumeration, HID keyboard/mouse, mass storage.
  Audio: AC97/HDA beep-to-WAV playback, synth through real device.
- VComputer C core: interpreter port, decode cache, device parity
  tests; target ≥2M insns/s and AIOS desktop screenshot from own
  emulator within minutes, shell interactive.
- Filesystem hardening: journaling or CoW, permissions, large files,
  fsck. Network: TCP retransmit/congestion sanity, IPv6 basics.
- AI v3: 10–30M params (Colab/Kaggle) or 5–15M (VM-only), ctx 512,
  BPE-lite tokenizer, trained on expanded OS/dialogue/English corpus;
  in-OS fine-tuning loop on ledger activity (self-training v2:
  adapter/LoRA-style update, persisted, eval-gated so it cannot
  silently degrade).
- Self-hosting tier 2 start: in-OS C compiler subset (Tiny C class)
  compiling user programs; kernel rebuild in-OS is tier 3, later.
- LOC ~22k–30k.

### Week 3 (1–7 Jan 2027) — notable or honest hobby
- Real-hardware boot proof: UEFI USB on a physical PC, photo/video
  receipt, driver fixes for whatever breaks (it will).
- VComputer hosts full AIOS session: GUI usable, network NAT,
  snapshot/restore, speed within 10–50× of QEMU TCG for this guest.
- AI: final v3 embedded, eval vs v1/v2, self-training demo where
  the OS measurably improves at its own tasks across reboots.
- Ledger handoff demonstrated end-to-end by a second AI (Gemini)
  and ideally an independent human reproducing the build.
- Release: versioned ISO + emulator + weights + docs + benchmark
  update; announcement only with receipts attached.
- LOC ~25k–40k retained. ISO with AI ~15–40 MB depending on model.

## Self-hosting tiers — honest timeline
- Tier 0 outer host: DONE (PROVEN).
- Tier 1 in-OS HTTP self-serving: week 1.
- Tier 2 in-OS compiler for user programs: week 2–3 subset.
- Tier 3 in-OS kernel rebuild: **not in 3 weeks** — needs mature
  compiler + libc + build tools; TempleOS took years to self-host.
  Claiming it early would be the exact overclaim this project avoids.
- Tier 4 bare-metal daily driver: months; hardware breadth is the wall.

## Risks
- **Mortality (highest):** quota exhaustion, Ben's time, competing
  projects (launcher, newmanventures.io, legal/power threads).
  Mitigation: publish early, ledger every milestone, small weekly
  releases over one big bang.
- **Quota/RAM:** weekly Muse limit resets 22 Dec; VM RAM already
  near-exhausted during sprints. Parallel builders must be throttled
  or they OOM each other. Colab/Kaggle auth not yet proven.
- **Correctness debt:** sprint code is dense and lightly tested vs
  vibeOS ~1,150 tests. SMP/TLS/USB will surface latent bugs;
  budget 30–50% of weeks 2–3 to debugging, not features.
- **Scope creep:** every subsystem invites a rabbit hole (browser
  engine, POSIX, GPU). The bundle is the product; depth only where
  it defends the bundle.
- **IP/disclosure:** source/ISO proprietary per Ben until advice;
  publishing for reproducibility conflicts with patent posture —
  decision needed week 1, not week 3.
- **AI corpus ceiling:** own-trained provenance is the claim; a
  bigger model on thin corpus garbles more confidently. Corpus
  quality > parameter count past ~10M.

## What makes it world-notable vs hobby (INFERENCE)
Notable if, by ~7 Jan 2027, all five receipts exist publicly:
1. Independent reproduction: stranger builds ISO from source, hash matches.
2. Own emulator boots own OS to usable GUI (video, not just serial).
3. Own-trained AI embedded + self-training improvement measured
   across reboots with eval gates.
4. Second AI completes ledger handoff cycle (rebuild/boot/verify/seal).
5. Real-hardware UEFI boot.
That combination — full stack ownership, AI provenance, AI-to-AI
handoff — has no comparable in the set above. Missing any two, it
remains an impressive hobby stack in a crowded Dec 2026 field where
vibeOS/Ginux/ringzero already took the headlines. Speed got AIOS
into the conversation; survival and receipts decide whether it stays.

## Sources
Local: BENCHMARK-2026-12-17.md, LEDGER.md, capability-pack READMEs,
vcomputer README/tests, ai-core/ai-core-v2 weights (PROVEN).
Web (17 Dec 2026): vibeOS github.com/DimitriFourny/vibeOS +
shippedbyagents.dev + i10x.ai count; Ginux systemadministration.net,
pbxscience.com, tokenstrom.com; SerenityOS github.com/SerenityOS/
serenity; Redox redox-os.org/faq, doc.redox-os.org; TempleOS
edgepedia.org/templeos, alb-lang.org/wiki/HolyC; Bochs/PCem/86Box
86box.net migration guide, emulation.gametechwiki.com; ringzero
github.com/tcsenpai/ringzero; llm.asm github.com/alesha-pro/llm.asm,
codesource.io; ChimaeraOS error417.com/labs/chimaeraos; Cifyr
github.com/sia-vanna/cifyr-v1; OSDev wiki.osdev.org/Projects;
Colab limits tensorcore.si, buildmodelai.com, dev.to TinyShakespeare
10M-param T4 run. Comparable figures are SOURCE-CLAIM throughout.
