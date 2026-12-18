# AIOS VComputer — native C / WASM track

Ben directed 17 Dec 2026 ~07:23 AWST: site GUI not showing, get rid of
the JavaScript engine, make it native. This is that engine: the whole
vcomputer (x86 16/32/64 subset + devices + e1000 virtual LAN) ported
from `../vcomputer.js` to freestanding C, compiled to wasm32 with
clang + wasm-ld (no emscripten needed) and natively with gcc.

Why faster: native u64 registers replace the JS lo/hi 32-bit shadow
pairs and BigInt mul/div; rd/wr/alu/decode inlined; no per-instruction
modulo in the run loop; rep movs/stos bulk paths kept.

## Files
- `vcomputer.c` — the emulator (~1,600 lines, no libc in core)
- `vcomputer.wasm` — wasm32 build, exports `vc_*` + memory
- `vcomputer-wasm.js` — loader exposing the same Machine surface as
  vcomputer.js (`load/run/serialOut/insns/mode/getFramebuffer/
  pushSerial/pushKey/pushMouse/disk`) for drop-in site swap
- `native_main.c` + `vcomputer-native` — native boot/bench harness
- `tests/wasm-test.mjs` — Node WASM boot proof
- `fb-proof-wasm.png` — framebuffer screenshot from the WASM run
- `build.sh` — rebuild both

## Proof (this VM, 1.5 CPU quota, contended — wall MIPS understates)
- Native 800x600: READY at 225M insns, DHCP lease 10.0.2.15,
  fb 480000/480000 nonblank, ~6,351 colours, 29.7 MIPS best run
- Native 1280x1024: READY at 325M insns (same count as JS port),
  24.8 MIPS contended
- WASM in Node 800x600: READY, serial identical incl. DHCP,
  fb full nonblank ~6,340 colours, 21.9 MIPS best contended run
  (JS port re-measured same VM/session: 2.2–3.5 MIPS, 78–101 s to
  READY at 800x600, 92 s at 1280x1024; serial byte-identical)
- GUI screenshot inspected: desktop, Terminal/Ledger/Browser/QPU-12
  windows, dock — renders correctly from WASM framebuffer

## Integration (parent/deploy track)
Serve `vcomputer.wasm` + `vcomputer-wasm.js`; replace
`new Machine({disk,vesaMax})` with
`await AIOSWasm.createMachine('/vcomputer.wasm',{disk,vesaMax})`.
Everything else (IndexedDB state, fullscreen, download, canvas blit)
unchanged. Run larger chunks than JS (e.g. 2–5M insns/frame) —
tab stays responsive and boot lands in seconds on a real CPU.
No Cloudflare deploy done from this track.

## Honest gaps
- Semantics mirrored from JS port incl. its quirks (SSE lane add/sub
  mapping, no NAT — virtual LAN DHCP/ARP/ICMP/DNS/HTTP only)
- Shell input after READY: tested in WASM, serial `help\r` not consumed
  (guest GUI redraw loop) — same behaviour as JS port, parity
- Browser (real Chrome/Android) boot UNVERIFIED — Node + native only
- Serial buffer caps at 4 MiB stored (total counted separately)
