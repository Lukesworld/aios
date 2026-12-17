# AIOS benchmark vs the world — honest assessment

Prepared 17 Dec 2026 AWST for Ben Luke Psaila. Scope: AIOS v0+v1 built
~04:13–04:49 AWST 17 Dec 2026, plus host, ai-core, screenshots, QPU-12,
VComputer status at writing. Later v2 work excluded.
Labels: **PROVEN** = local receipt (hash/log/screenshot/test);
**SOURCE-CLAIM** = comparable project's own reporting, not independently
verified here; **INFERENCE** = assessment. No hype.

## Executive summary for Ben

Straight answer: **as an operating system, AIOS is not advanced by world
standards. As a combination built at this speed by this team, it is
genuinely unusual.**

- Capability: bottom tier of the named comparables. SerenityOS (since
  2018), Redox (since 2015), TempleOS (~decade, one man), vibeOS
  (259k lines Rust, 4 days), Ginux (139k lines, boots Rocky Linux 10),
  ringzero (2–4B-param LLM in ring 0) are all far deeper systems.
  AIOS v1 is ~2,900 dense lines of C/asm, no scheduler/preemption, no
  Ring3 ELF/syscalls, no TLS/UEFI/USB/sound/SMP, direct DNS failing in
  sandbox, real hardware UNVERIFIED (LEDGER.md, ARCHITECTURE.md).
- Speed: top tier. Direction 04:13 → v0 boot-proven 04:26 → v1
  boot-proven 04:49 AWST: **36 minutes** for two from-scratch ISO
  iterations with GUI, network, filesystem, persistence, own AI.
  vibeOS took 4 days, Ginux 11 days, Anthropic's reported OS 8 days /
  1,000+ agents (SOURCE-CLAIM). Caveat: AIOS is ~50–90× smaller in
  code, and QPU-12/AI-core/Gemini design work preceded the window.
- Combination: no comparable found doing **all** of: from-scratch OS +
  modern GUI + own-trained (not pretrained) AI embedded + in-OS
  self-training with persisted weights + quantum simulator program +
  hash-chained ledger as OS memory + AI-to-AI ISO handoff protocol +
  self-running host + own virtual computer that boots it. Each element
  exists elsewhere; the bundle, in one 285KB ISO, appears rare.
  INFERENCE from search, not exhaustive proof.
- Potential: high relative to size, because the seams are the product —
  ledger/handoff, self-training loop, host API, VComputer. Mortality
  risk is the real benchmark: most hobby OSes die (OSDev: 112 of 213
  projects disappeared 2004–2006; 58 of 175 active as of 1 Jan 2018).

## What AIOS actually is (PROVEN receipts)

- v0 ISO 71,680 B SHA cf088020…aca3, boot-proven QEMU, 800×600 GUI.
- v1 ISO 284,672 B SHA 2bfb3822…b111, kernel 233,920 B, state disk
  1MiB; boot log + 1280×1024 screenshot inspected; 10 sequential
  interface screenshots, every app opened via dock clicks, serial
  receipts (screenshots/README.md).
- GUI: backbuffer compositor, alpha-glass rounded windows, aurora
  wallpaper, 4 themes/accents persisted, dock, widgets, drag/focus/
  close/minimise, DejaVu typography. Flaws inspected: overlap, no
  maximise, browser text concatenation/clipping, AI text clipping,
  UTC clock, empty Files/Settings areas.
- Network: own e1000 driver, ARP/IPv4/ICMP/UDP/DHCP/DNS/TCP/HTTP;
  DHCP lease, ping, host page + real example.com via labelled proxy.
  Direct DNS FAIL in sandbox (query correct on wire, pcap).
- Filesystem: LedgerFS-lite on ATA state disk; create/list/read/
  write/delete/mkdir, editor save/load, persistence across reboot
  (ledger, weights, program, theme) PROVEN.
- AI: ai-core byte transformer 87,680 params, trained from scratch,
  loss 4.85→0.17, int8 weights 87,832 B embedded, freestanding C
  inference, answers OS questions, garbles out-of-domain. In-OS
  self-training MLP 24,768 params, backprop inside OS, loss
  3.039→2.101 / 20k steps, weights persisted/reloaded PROVEN.
  AI does not control the OS; sum100 was asmfull, not AI.
- QPU-12: 12-qubit statevector simulator program (Grover N=16) in OS;
  full Go version in Linux AIVM ISO. Classical software, no quantum
  hardware, no mining advantage, forgeable signatures (IP-RECORD.md).
- Ledger/handoff: hash-chained entries for boot/net/AI/fs/theme,
  export, HANDOFF.json with ISO hash/build/verify/next steps.
- Host: self-running QEMU host, localhost dashboard/API, allowlist
  commands, snapshots with SHA manifests, auto-restart proven incl.
  kill -9 recovery; portable bundle zip. Systemd unit not installed.
- VComputer: own x86 emulator (Python), boots AIOS v1 boot image
  through long mode to DHCP lease PROVEN, 19/19 device tests, virtual
  LAN/NAT/port-forwarding, device map with STUB labels. ~140k insns/s:
  GUI/shell interactive use UNVERIFIED, speed is the wall.
- Team: Ben (direction/selection) + Muse + subagents (build/verify)
  + Gemini (QPU-12 sprints, architecture critique). No human typed
  the kernel; equally, no single AI did it alone.

## Comparables (SOURCE-CLAIM unless noted)

| Project | Age/time | Scale | What it has that AIOS lacks | What AIOS has that it lacks |
|---|---|---|---|---|
| SerenityOS | 2018–now, community | huge C++ monorepo | Preemptive kernel, POSIX, own browser engine (Ladybird), JS/Wasm, TLS, IDE, ports, SMP, 3 archs | Own-trained AI, self-training, QPU, ledger handoff |
| Redox | 2015–now, 97 contributors (2024) | Rust microkernel, ~1,700 ports | Microkernel isolation, relibc/POSIX, RedoxFS, Orbital GUI, NetSurf, real-hardware tested, package manager | Same AI/QPU/ledger bundle |
| TempleOS | ~decade, Terry Davis solo | ~100–120k lines HolyC | Own language+JIT compiler, self-hosting (recompiles itself in seconds), 3D graphics, games, RedSea FS | Network (TempleOS deliberately none), modern GUI res/colour, AI, QPU |
| vibeOS | 30 Nov–3 Dec 2026, 4 days, Claude agents | 259k lines Rust, 42 programs, ~1,150 tests | SMP scheduler, VM, CoW FS, TCP/DNS, TLS 1.3, SSH, compositor, 10ms to desktop, 11MiB idle | Own-trained/self-training AI (it ships API coding agent), QPU, ledger, own emulator |
| Ginux | 11 days, Codex GPT-5.6, ~$8k reported | 139k lines, 1,097 commits | Linux ABI: 82/375 syscalls full, boots Rocky 10+systemd, UEFI | GUI/desktop, AI in OS, QPU, ledger |
| Anthropic OS demo | 8 days, 1,000+ agents, Nov 2026 | undisclosed, no source | Reportedly boots real laptop, installer, login, Claude built in | Public artefacts/hashes; own-trained AI; QPU; ledger. Theirs UNVERIFIED externally |
| ringzero | Nov–Dec 2026 | Rust kernel + asm inference | Qwen3.5 2B/4B + 0.6B embedder in ring 0, tools, semantic memory, HTTPS, desktop, evals (88–93% turns) | Own-trained weights (theirs pretrained/fine-tuned Qwen), self-training in OS, QPU, tiny size (theirs 6–8GB guest) |
| llm.asm | Nov–Dec 2026 | 24KB bare-metal OS + 614MB weights; flagship 35B on RTX 3090 claimed | Real LLM inference bare metal, ~79–150 tok/s claimed, GPU bring-up, Tiny C hot-reload, self-evolving claims | General OS/GUI/FS/network breadth, own-trained model, QPU, ledger |
| ChimaeraOS | multi-year, pre-v1.0 | freestanding C | Qwen2 0.5–2.5B in-kernel, LoRA continuous learning, spiking NN perception, privacy broker (all SOURCE-CLAIM, no public artefact found) | Proven bootable ISO + receipts today |
| Cifyr | Dec 2026 | teaching OS ISO | OpenQASM 3 statevector simulator in-kernel, multi-user, job queue/quotas/audit | GUI, AI, self-training, ledger handoff |

Sources: SerenityOS GitHub/Wikipedia; Redox Wikipedia/LWN; TempleOS
Edgepedia/TechRepublic 2014; vibeOS README via blog.manig.dev,
shippedbyagents.dev, stringers.io (Dec 2026); Ginux via
markiandelacruz.com, stringers.io, Medium (Oct–Nov 2026); Anthropic OS
via blog.lexx.in, tokenstrom.com (Nov 2026, company-reported);
ringzero GitHub/HuggingFace/blog (Nov–Dec 2026); llm.asm GitHub,
codesource.io (Dec 2026); ChimaeraOS error417.com; Cifyr GitHub;
OSDev wiki Projects page. Full URLs in session search results;
comparable figures are their reporting, not re-measured here.

## Dimension rankings (named set of 10 + AIOS)

1. **Capability/depth:** AIOS 10th–11th. Only Cifyr is comparable in
   shallowness. Everyone else has schedulers, memory protection,
   POSIX or ABI compatibility, TLS, or billion-param models.
2. **GUI:** modern look, shallow function. Prettier than TempleOS
   (640×480/16 colours by design) and ringzero/llm.asm consoles;
   far behind Serenity/Redox/vibeOS window systems in behaviour.
   Count with better GUI behaviour: at least 4.
3. **Network:** real stack, partial proof. DHCP/TCP/HTTP proven;
   direct DNS/TLS/SSH absent. Behind Serenity, Redox, vibeOS,
   ringzero, Ginux. Ahead of TempleOS (none, deliberate).
4. **Filesystem:** lite but persistent and ledger-integrated. Behind
   every comparable except llm.asm RAM-FS. No permissions, journaling,
   or large-file story.
5. **AI in OS:** split verdict. Model power: last by orders of
   magnitude (87k params vs 0.6B–35B pretrained). Provenance:
   first — only AIOS (in this set) trained its embedded model from
   scratch with no downloaded weights. Self-training inside the OS
   with persisted weights: AIOS proven at toy scale; ChimaeraOS
   claims LoRA/STDP continuous learning, llm.asm claims self-evolving
   + Mini-GPT trainer — both SOURCE-CLAIM, larger if true.
6. **Quantum simulator:** QPU-12 in-OS is unusual; Cifyr does the
   same class of thing (OpenQASM statevector, Grover demo) arguably
   more generally. Count comparable: 1–2. Capability itself is
   textbook; 12 qubits is below free simulators (25–30 qubits).
7. **Ledger/handoff:** strongest differentiator. Hash-chained OS
   memory + HANDOFF.json + host API + snapshots designed for
   AI-to-AI transfer. Cifyr audit log and ringzero crash reports are
   partial analogues. No comparable found with the full protocol.
8. **Virtual computer/host:** VComputer booting its own OS to DHCP is
   genuinely uncommon for a hobby stack; QEMU/Bochs-class emulators
   are vastly more capable, and TempleOS/Serenity self-host their
   builds, which AIOS cannot yet. Host auto-restart/API/snapshots:
   solid, conventional.
9. **Build speed:** fastest in set for a bootable GUI OS iteration
   (36 min v0+v1), with the size caveat. Lines/day comparisons
   flatter vibeOS/Ginux; wall-clock to first desktop flatters AIOS.
   Honest framing: AIOS traded depth for speed and breadth of
   subsystems touched.
10. **Team composition:** unusual. Human director + two different
    frontier AIs (Muse build/verify, Gemini design/QPU sprints) +
    subagent swarm, adversarial critique loop. vibeOS/Ginux/Anthropic
    are single-vendor agent teams; Serenity/Redox/TempleOS human.
11. **Size:** 285KB ISO is exceptionally small for GUI+net+FS+AI+QPU.
    llm.asm OS binary is smaller (24KB) but needs 614MB weights;
    vibeOS image 10.8MiB; ringzero ISOs gigabytes. AIOS wins
    total-system size in this set.
12. **Proof rigour:** above hobby median, below vibeOS. Hashes,
    boot logs, screenshot inspection, flaw lists, attribution
    corrections, PROVEN/UNVERIFIED labels. Missing: public repo,
    independent reproduction, test suite depth (vibeOS ~1,150 tests;
    AIOS verify script + 19 VComputer tests), real-hardware proof.

## Genuinely unusual vs refuted

Unusual (INFERENCE, search-bounded): the full bundle in one tiny ISO;
own-trained embedded AI + in-OS self-training + QPU + ledger handoff;
two-vendor AI team with human director; own emulator booting own OS
same morning; 36-minute v0→v1 with receipts.

Refuted / do not claim: quantum computer or mining advantage;
AI controlling the computer or writing sum100; general LLM ability;
production readiness; patent-strength novelty for QPU-12 alone;
direct internet (proxy-assisted, DNS failing in sandbox);
real-hardware boot; self-hosting (VComputer speed wall, no in-OS
compiler for the kernel yet).

## Potential — what would move the ranking

1. Survive: publish repo + reproducible build; mortality is the
   benchmark most hobby OSes fail.
2. Ring3 ELF + syscalls + scheduler: moves capability from demo to OS.
3. TLS + direct DNS + UEFI: moves network/hardware from partial to real.
4. Bigger own-trained model + self-training on real OS activity:
   defends the one dimension where AIOS leads on provenance.
5. VComputer speed (C core / block translation): self-hosting proof.
6. Gemini completes a handoff cycle: rebuild, boot, verify, seal,
   return — converts ledger protocol from design to demonstrated loop.

Verdict: **capability 2/10 vs world, combination 8/10, speed 9/10,
proof honesty 8/10, potential 7/10 if it survives.** The advanced
thing is not any single subsystem. It is that all of them exist,
boot, and receipt themselves, in 285KB, built in a morning.
