# AIOS stack — commercial potential & feasibility report

Prepared 17 Dec 2026 AWST for Ben Luke Psaila. Question: what is the
commercial potential of the AIOS stack (own x86 emulator + own OS +
own-trained self-training AI + hash-chained ledger handoff + QPU
simulator), honestly assessed?

Labels: **PROVEN** = local receipt (hash/log/test/screenshot);
**SOURCE-CLAIM** = vendor/project's own reporting, web-checked
17 Dec 2026, unaudited; **INFERENCE** = assessment; **PROJECTION** =
estimate with stated assumptions. Currency USD unless stated AUD.
No hype. This is not financial or legal advice.

## Executive answer

**The market AIOS points at is real and suddenly large; AIOS as it
stands today is not yet a product that market can buy. The money is
not in "an operating system" — it is in renting safe computers to AI
agents, and in proving what an agent did. AIOS's sellable wedge, if
one exists, is the second: a tiny, fully-owned, deterministic,
ledger-sealed agent machine whose every action can be replayed and
audited. That wedge is a niche inside a booming category, not the
category itself.**

- PROVEN: the stack exists and boots — own emulator (27 devices)
  booting own OS (GUI/net/FS/crypto/scheduler/ELF/games/QPU) with
  own-trained AI embedded (2.17M int8 weights, no downloaded model),
  in-OS self-training, hash-chained ledger, AI-to-AI ISO handoff
  design. ~8,300 dense lines built in ~1 hour under Ben's direction.
- SOURCE-CLAIM: the agent-sandbox market exploded in 2026. E2B
  reported passing US$100M annualised run rate Nov 2026 (headline
  US$120M, unaudited, up from ~US$8M a year earlier) on US$32–38M
  raised; Daytona reported US$1M→US$100M run rate in four quarters,
  US$91M raised, US$1B valuation Oct 2026. Both rent isolated
  computers to agents at an identical US$0.0504/vCPU-hour +
  US$0.0162/GiB-hour.
- INFERENCE: those numbers prove demand for the *category*, not for
  AIOS. E2B/Daytona sell Linux compatibility, millisecond starts,
  SDKs, GPUs, Windows/macOS desktops and enterprise compliance.
  AIOS sells none of that today: emulator ~90–140k instructions/sec
  (GUI draw takes minutes), no TLS, no UEFI, real-hardware boot
  UNVERIFIED, AI is a 2.17M-param toy. Competing head-on is not
  feasible in 12 months. Competing on *auditability, determinism,
  sovereignty and education* might be.
- PROJECTION (12 months, detail §7): conservative ~A$0–2k
  (portfolio/sponsorship only); base A$5k–40k (education kits,
  consulting, small licences, grants); bull A$100k–500k (one
  anchor customer/grant/acqui-hire-style licence for the
  audit/replay wedge). Seven figures in year one would require
  venture funding and a team — possible in this market, not the
  base case, and it changes what the project is.

## 1. What AIOS actually is today (PROVEN, 17 Dec 2026)

From `PROJECTION-3-WEEKS.md` / `BENCHMARK-2026-12-17.md` receipts:

- **VComputer**: own x86 emulator, Python stdlib, 1,552 lines, 27
  virtual devices (COM1–4, LPT, PS/2, VESA 1280×1024×32, ATA,
  e1000 + virtual LAN DHCP/ARP/ICMP/DNS/HTTP + NAT, RTC, PCI,
  ACPI/USB/audio stubs labelled). Boots AIOS 16-bit → protected →
  long mode → LedgerFS → ai-core load → PCI → e1000 → DHCP.
  19/19 device tests. Speed wall: ~90–140k insns/s.
- **AIOS OS**: v1 ISO 284,672 B, v2 ISO growing (542,720 B sprint
  snapshot; 2.6 MB by 05:19 AWST with AI embedding in progress).
  Glass GUI, own TCP/IP stack, LedgerFS-lite persistence across
  reboot, browser via labelled proxy, direct DNS failing in
  sandbox, no TLS/UEFI/USB/audio/SMP yet, real hardware UNVERIFIED.
- **Capability pack** (host-proven): ChaCha20-Poly1305/HMAC/HKDF
  21/21 official vectors, HTTP server 14/14, scheduler/syscalls/
  Ring3 ELF loader 15/15 (in-QEMU Ring3 UNVERIFIED), games
  snake/calc/paint/synth 55/55, QPU 20-qubit bench measured
  (0.94 shots/s, 16 MiB — simulation wall).
- **AI**: v1 87,680 params (loss 4.85→0.17); v2 int8 weights
  2,176,984 B own corpus, no pretrained weights, no personal data.
  In-OS self-training MLP loss 3.039→2.101 over 20k steps,
  persisted across reboot. The AI does not control the OS.
- **Ledger/handoff**: hash-chained entries, HANDOFF.json, outer
  host API/snapshots/auto-restart proven incl. kill -9 recovery.
  Full second-AI (Gemini) handoff cycle not yet completed.
- **QPU**: classical simulator, 12 qubits in-OS (20 host-benched),
  Grover N=16 in-OS, no quantum hardware, no mining advantage,
  signatures forgeable as implemented in Sprint 17 (hardcoded seed)
  — see `~/workspace/ip-record/IP-RECORD.md`. Commercially QPU is
  a teaching/demo feature, not a product.

Capability verdict (INFERENCE, consistent with benchmark):
individually bottom-tier vs every comparable; combination and
build speed genuinely unusual. Commercialisation must sell the
combination, because no single layer wins on capability.

## 2. The market: agent sandboxes (SOURCE-CLAIM, Dec 2026)

The clearest commercial signal in computing right now: **AI agents
need their own computers, and companies rent them by the second.**

| Player | What it sells | Pricing (Dec 2026) | Scale signals |
|---|---|---|---|
| **E2B** | Firecracker microVM sandboxes, code interpreter + desktop, Apache-2.0 infra | US$0 Hobby (+US$100 credit), US$150/mo Pro; US$0.0504/vCPU-h + US$0.0162/GiB-h; 2vCPU/4GiB = US$0.1656/h | US$21M Series A Jul 2025 (Insight), US$32M total then, US$38M reported Nov 2026; reported >US$100M run rate Nov 2026, 2B sandboxes started, 88–94% of Fortune 100 signed up (sign-ups ≠ paid) |
| **Daytona** | Agent sandboxes Linux/Windows/macOS/GPU, <90 ms start, snapshot/fork | No plan fee; identical US$0.0504/vCPU-h + US$0.0162/GiB-h, US$200 credit, GPU H100 ~US$2.47–3.95/h reported | US$24M Series A Feb 2026, US$60M Series B Oct 2026 at US$1B valuation, US$91M total; reported US$1M (Jul 2025) → US$100M run rate (Oct/Nov 2026); customers incl. Meta/Cohere/Writer/LangChain (company-listed) |
| **Modal** | Serverless GPU/CPU + sandboxes | US$0 Starter (+US$30 credit), US$250/mo Team; sandbox CPU ~US$0.1419/core-h, RAM US$0.024/GiB-h; GPU T4 ~US$0.54/h → B300 ~US$9/h | Established serverless AI platform; sandbox is one product line |
| **Unikraft Cloud** | Unikernel microVMs from Dockerfiles, <10 ms cold start, scale-to-zero | Hobby US$0, Team US$39/mo, Pro US$199/mo, Enterprise custom/BYOC | NEC Labs spin-out, seed-funded (US$6M seed reported Oct 2025); customers listed Prisma/Netlify/Axiom/FlutterFlow |
| **Firecracker** | AWS open-source microVM monitor (Apache-2.0), ~50k lines Rust | Free; you operate it | Runs Lambda/Fargate at trillion-invocation scale; substrate under E2B/Fly.io/Bedrock AgentCore. Proves the layer is commodity — value sits above it |
| **"Agent OS" startups** | Orchestration/governance layers marketed as operating systems for agents | Enterprise, undisclosed | Sycamore US$65M seed Mar 2026 (ex-Atlassian CTO, Coatue/Lightspeed); Lumbra US$25M Series A (classified/regulated networks); Airrived US$6.1M seed; Lua €4.9M seed. Note: these are *not* literal OSes — no kernel, no emulator. The label is marketing; the money follows governance/trust |
| **Sovereign/offline AI boxes** | Local-LLM appliances, air-gapped | US$2,995–7,995 hardware (PrivPC/Phoenixtekk class); appliance subscriptions US$299–3,500/mo, air-gapped installs from ~US$120k (vendor pages) | Real but fragmented integrator market; buyers pay for data staying home, models are open-weights 28–120B — AIOS's 2.17M model is not comparable as an assistant |

Read-across for AIOS (INFERENCE):

1. **Price anchor**: a rented agent computer costs ~US$0.11–0.17/h.
   Nobody will pay a premium for a slower, Linux-incompatible one.
   AIOS cannot win a per-hour sandbox price war — ever, at this
   scale. Don't enter that fight.
2. **Where margin lives**: trust, audit, compliance, sovereignty,
   and distribution (SDKs, integrations, enterprise sales). Sycamore's
   US$65M seed for "trusted agent OS" with no kernel proves buyers
   pay for *control and proof*, which is exactly AIOS's ledger/
   replay story — at toy scale today.
3. **Open-core is the category norm**: E2B infra Apache-2.0,
   Daytona was AGPL (repo archived Jun 2026, core went private —
   a cautionary tale), Unikraft BSD-3 + commercial cloud,
   Firecracker Apache-2.0. Free core, paid cloud/enterprise.
4. **Emulators/OSes alone don't monetise**: QEMU (GPLv2, no paid
   product, donation/sponsor supported since 2003) and Bochs
   (LGPL) are free infrastructure. SerenityOS monetised at ~zero;
   its offspring Ladybird became a donation-funded nonprofit
   (US$1M seed pledge, sponsorships US$1k–100k/yr, explicitly no
   user monetisation, alpha Nov 2026). TempleOS never monetised.
   Lesson: from-scratch systems earn reputation, donations and
   jobs — not licence revenue — unless wrapped in a service.

## 3. Market-by-market feasibility for AIOS

### 3.1 AI agent sandbox / runtime — NOT FEASIBLE head-on
Buyers need Linux binaries, Python/Node, browsers, GPUs, <100 ms
starts, SOC 2. AIOS offers a custom OS, Python-speed emulation and
a toy AI. Gap is years and a team. **Verdict: no.** The only
sandbox-adjacent wedge is §3.2.

### 3.2 Deterministic replay / audit / provenance — THE WEDGE
Problem (INFERENCE, supported by Sycamore/Lumbra funding signals):
enterprises deploying agents cannot prove afterwards exactly what
the agent's computer did, in what order, with what inputs. Logs are
mutable; cloud sandboxes are opaque.
AIOS angle: a machine small enough to own end-to-end — emulator +
OS + ledger — where every boot, command, network lease, training
step and handoff is hash-chained and sealed, and the whole machine
state is a transferable ISO + state disk another party (human or
AI) can boot and verify. Deterministic emulator = replayable
execution, in principle bit-for-bit.
Honest gaps: determinism not yet proven across runs (timers/RTC/
network need virtualisation discipline), ledger signing keys need
real custody (Sprint 17 seed is forgeable), no compliance
certifications, no customer yet. This is a *research-grade demo of
a real enterprise need*. Sellable first as: paid pilot / consulting
artefact / grant-funded prototype, not SaaS.
**Verdict: feasible as niche wedge; the only B2B story with a moat.**

### 3.3 Education — FEASIBLE, SMALL, REAL
A complete computer a student can read: emulator (1,552 lines) →
bootloader → kernel → GUI → network → AI training itself, in
~8,300 lines, bootable ISO, QPU simulator for quantum teaching.
Comparables: xv6 (MIT), TempleOS/SerenityOS as inspiration,
Raspberry Pi education ecosystem. Revenue shapes: course/kit
licences to schools/bootcamps (A$500–5k per cohort), paid
workshops, book/video series, Patreon/sponsorship. Ceiling is low
but it is the fastest honest dollar and builds the audience every
other market needs. **Verdict: feasible; start here for revenue,
not scale.**

### 3.4 Embedded / kiosk — NOT YET
Kiosk/embedded buyers need drivers (touch, printers, payment),
TLS, OTA updates, hardware support matrix, certifications. AIOS
has none; real-hardware boot is UNVERIFIED. A 285 KB GUI OS is
attractive *if* it boots reliably on target hardware — that's a
6–12 month hardening project before first pilot. **Verdict: park;
revisit after UEFI + real-hardware proof.**

### 3.5 Sovereign / offline AI appliance — MISALIGNED TODAY
Market pays US$3k–8k/box for 28–120B open models offline. AIOS's
own-trained 2.17M model cannot substitute; bundling someone else's
open model destroys the "own AI" story and enters a hardware
integrator fight. The sovereign angle that *does* fit: an
air-gapped, auditable agent machine for regulated/classified
workflows (Lumbra's US$25M thesis) — same wedge as §3.2, sold as
appliance + support. **Verdict: only via §3.2; not as an LLM box.**

### 3.6 Dev tooling — FEASIBLE AS OPEN-CORE FUNNEL
Deterministic emulator + ledger as a debugging/replay tool for
agent developers ("replay the exact machine state when your agent
went wrong"). Free core, paid hosted replay/audit reports. Needs
C-core speed (≥2M insns/s target) and an SDK before developers
care. **Verdict: feasible year-two; funnel, not first revenue.**

### 3.7 Licensing — WEAK ALONE
Nobody licences a hobby OS/emulator against free QEMU/Bochs/
Firecracker. Licence value exists only bundled: audit-wedge IP,
education curriculum, or acqui-hire. **Verdict: no standalone
licence business.**

### 3.8 Open-core + sponsorship — THE DEFAULT SHAPE
Category norm (§2) and Ladybird precedent: open the core, charge
for hosted/enterprise/education/support, accept sponsorships
US$1k–100k/yr tiers. Conflicts with patent-first strategy
(IP record §9): publishing source is a disclosure decision.
**Verdict: recommended shape if Ben chooses publish-over-patent;
decision gate §8.**

## 4. Moat honesty

**What is actually defensible (INFERENCE):**
- Combination + provenance: own emulator booting own OS with
  own-trained (no downloaded weights) self-training AI and
  ledger-sealed AI-to-AI handoff. No comparable found doing the
  full bundle (search-bounded). First-mover narrative is real but
  perishable — vibeOS/Ginux-class teams ship 100k+ lines in days;
  a funded team could replicate the bundle in weeks if it mattered
  to them. Speed of iteration is the moat, and it must be fed.
- Audit/replay architecture: small enough to be fully owned and
  inspected — incumbents *cannot* offer this without rebuilding;
  their stack is Linux + Firecracker + cloud opacity by design.
- Ben + agent-team build velocity, if sustained and documented
  publicly with receipts. Reputation compounds; code alone doesn't.

**What is not a moat:**
- Capability: every layer is individually weaker than free
  alternatives (QEMU, Linux, Qiskit, any open LLM).
- QPU: textbook Grover, classical oracle, no advantage, forgeable
  signatures as implemented. Zero commercial moat; teaching value
  only. Never sell "quantum" claims — legal/reputation risk.
- IP: per IP record — QPU-12 alone weak patent material (prior art
  everywhere); stronger candidates are the handoff protocol and
  in-OS self-training combination, still known-elements, needing
  professional search; AI cannot be inventor in Australia (DABUS);
  copyright covers expression, not ideas; names AIOS/QPU-12 likely
  crowded/descriptive, AetherOS more distinctive (unconfirmed).
  Budget reality: provisional ~A$100–110 govt fee, attorney to
  grant A$8k–25k AU-only, PCT +A$15k–60k. Patent spend before
  revenue is a bet, not a moat.
- Data/network effects: none yet. No users, no corpus advantage.

## 5. Costs to commercialise (PROJECTION)

Lean, Ben + agent team, 12 months:
- Infrastructure: domain/hosting/Cloudflare ~A$0–50/mo; GPU bursts
  for AI v3 (Colab/Kaggle free → Modal T4 ~US$0.54/h paid) A$0–200/mo.
- Legal/IP: trademark search/file ~A$500–2k; patent opinion
  A$3k–10k if pursued; company/ABN/accounting A$1k–3k.
- Compliance (only if enterprise wedge): SOC 2 readiness is
  US$20k–100k+ — defer until a paying pilot demands it.
- Ben's time: the real cost. Opportunity cost vs launcher,
  newmanventures.io, legal threads. Agent compute quota is the
  binding constraint (22% weekly used 17 Dec, reset 22 Dec).
- Hardware (appliance path only): A$1k–5k prototyping.
Total cash to first revenue: **A$2k–15k** lean; enterprise-grade
adds an order of magnitude. No inventory, no payroll assumed.

## 6. Go-to-market via newmanventures.io

Current state (PROVEN from records): newmanventures.io on
Cloudflare returns 530 (origin not deployed); scaffold exists
(apex/www/app/games/api/control, tests passing), deploy awaiting
Ben's explicit yes; SPF record ready, unconfirmed.
GTM sequence (INFERENCE):
1. **Ship the site** (one yes): portfolio + AIOS page with boot
   video, ISO download (post IP decision), ledger/handoff explainer,
   benchmark/projection honesty pages. Credibility asset for every
   other step.
2. **Publish receipts, not claims**: reproducible build hash,
   emulator GUI video, self-training measured gain, second-AI
   handoff cycle, real-hardware boot — the five world-notable
   receipts from the 3-week projection. Each is a launch moment.
3. **Education wedge first**: free ISO + curriculum teaser →
   paid workshop/kit; schools, bootcamps, meetups (Perth first).
4. **Audit-wedge pilots**: target regulated SMBs, legal/finance
   agent deployers, defence-adjacent contractors (Lumbra signal);
   sell a fixed-price "agent audit machine" pilot (A$5k–25k),
   delivered as appliance/ISO + replay reports. Consulting-shaped
   revenue before product-shaped.
5. **Sponsorship/open-core** once public: GitHub Sponsors tiers
   modelled on Ladybird (US$1k–100k), support contracts.
6. **Grants**: Australian R&D/innovation grants, university
   partnerships (education + sovereign AI angles) — slow, real,
   non-dilutive.
Explicitly not GTM: per-hour sandbox cloud, app store, consumer
   OS marketing, quantum-mining anything.

## 7. Revenue scenarios — 12 months (PROJECTION)

Assumptions: Ben directs, agent team builds, no employees, IP
decision made month 1, site shipped month 1, 3-week technical
projection roughly delivered.

| Scenario | What happens | Revenue (A$) | Probability (INFERENCE) |
|---|---|---|---|
| **Conservative** | Site + ISO public, small audience, donations/sponsorship trickle, no pilots | 0–2,000 | ~45% |
| **Base** | Education kits/workshops (2–6 cohorts), 1–3 consulting/pilot engagements at A$5k–15k, sponsorships, maybe a small grant | 5,000–40,000 | ~40% |
| **Bull** | Anchor audit-wedge customer or grant A$50k+, education traction, sponsorship tier lands, licence/acqui-hire interest | 100,000–500,000 | ~12% |
| **Venture path** | Raise pre-seed/seed on agent-audit thesis (category comps: Sycamore US$65M seed is the ceiling signal, not the expectation), hire team | Funding, not revenue; dilution + obligations | ~3% without relocation/network; higher with anchor customer first |

Costs against base case: A$2k–15k cash + Ben's time. Base case is
profitable-but-small; bull case is life-changing-but-unlikely;
conservative case still leaves a portfolio asset that raises
Ben's value in every other venture (launcher, webmaster, agent
team). Downside is bounded if spend gates (§8) are respected.

## 8. Risks and decision gates

Risks (INFERENCE): mortality (most OS projects die; OSDev data
112/213 vanished 2004–06), correctness debt (30–50% of time will
be debugging), quota/RAM ceilings, incumbent replication, IP
disclosure destroying patent option, AI-authorship ownership
uncertainty (Google/Meta terms), enterprise sales cycle length,
Ben's bandwidth across competing threads (power, legal, launcher),
reputation risk if quantum/AI capability is oversold — mitigated
by the proof-label discipline already in use.

Decision gates (stop/go, in order):
1. **IP vs publish** (month 1): attorney opinion on handoff/
   self-training claims, or open-core. Everything downstream
   depends on this. Default if undecided: publish nothing new,
   keep building privately — but that also delays GTM step 1.
2. **Site ship** (month 1): Ben's yes to deploy newmanventures.io
   + SPF. No site, no funnel.
3. **Five receipts** (by ~7 Jan 2027): independent rebuild
   hash-match, emulator GUI video, measured self-training gain,
   second-AI handoff, real-hardware boot. Miss ≥2 → reposition as
   education/portfolio, drop enterprise wedge spend.
4. **First dollar test** (month 3): one paid workshop, kit,
   sponsorship or pilot LOI. Zero → conservative scenario is
   live; cut costs to hobby level.
5. **Anchor test** (month 6–9): one A$25k+ pilot/grant/licence.
   Hit → bull path, consider company structure + trademark +
   compliance budget. Miss → base case; keep lean.
6. **Venture gate** (only after anchor): raise only with customer
   proof; category heat (E2B/Daytona/Sycamore) is not a substitute.

## 9. Bottom line

Commercial potential: **real, niche, and back-loaded.** The agent-
computer market is booming (US$100M run rates, US$1B valuation,
US$65M seeds — all SOURCE-CLAIM), but AIOS cannot sell what that
market buys today. It can sell what that market is starting to
need next: proof. A tiny machine you own completely, that records
everything in a sealed ledger and can be replayed bit-for-bit, is
a credible wedge into audit/education/sovereign niches worth
A$5k–40k in year one on the base case, with a bull tail to
A$100k–500k if an anchor lands. The alternative — competing as a
general sandbox/OS — is not feasible and should not be attempted.
Protect the option cheaply: decide IP-vs-publish, ship the site,
earn the five receipts, test for first dollar by month 3.

## Sources (web-checked 17 Dec 2026)

- E2B pricing/funding/run rate: https://codetycoon.dev/blog/e2b-pricing ·
  https://e2b.dev/resources/series-a ·
  https://venturebeat.com/ai/how-e2b-became-essential-to-88-of-fortune-100-companies-and-raised-21-million ·
  https://www.ylabator.dev/research/e2b
- Daytona pricing/funding/run rate: https://www.arr.club/research/how-daytona-went-from-1m-to-100m-in-four-quarters ·
  https://aitoolsync.com/tool/daytona · https://agentscamp.com/tools/daytona
- Modal pricing: https://www.revoyant.com/product/modal ·
  https://www.hostfleet.net/modal-pricing-guide-2026/
- Unikraft: https://createos.sh/vs/unikraft-cloud ·
  https://rywalker.com/research/unikraft · https://apis.io/plans/unikraft/unikraft-plans-pricing/
- Firecracker: https://www.browserbase.com/blog/what-is-firecracker ·
  https://cloudparts.dev/technologies/firecracker/
- Agent-OS startups: https://markets.financialcontent.com/dailypennyalerts/article/bizwire-2026-3-30-sycamore-raises-65m-to-build-the-trusted-agent-operating-system-for-the-enterprise ·
  https://neodrop.ai/post/uU6GLnpHXjV ·
  https://siliconangle.com/2026/02/03/airrived-says-agentic-ais-breakthrough-moment-arrived-raising-6-1m-seed-funding/
- Ladybird/SerenityOS monetisation: https://ladybird.org/ ·
  https://www.infodivelabs.com/blog/ladybird-browser-engine-why-it-matters
- QEMU business model: https://akta.pro/company-profiles/000tmzd/qemu ·
  https://wiki.licenseware.io/wiki/qemu-licensing/
- Sovereign AI boxes: https://privpc.com/ · https://www.phoenixtekk.com/ai-box ·
  https://demo.aitherium.com/pricing
- Local receipts: `~/workspace/ai-os/PROJECTION-3-WEEKS.md`,
  `~/workspace/ai-os/BENCHMARK-2026-12-17.md`,
  `~/workspace/ip-record/IP-RECORD.md`, `~/workspace/ai-os/LEDGER.md`
