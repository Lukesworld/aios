# Games + QPU-20 capability pack

Freestanding C modules for AIOS v2, plus a host harness that renders
them to screenshots and tests them. Nothing here edits `src/*`;
integration into the ISO is a copy-in + wiring job (below).

## Contents

| Module | What | State size |
|---|---|---|
| `src/fb.{c,h}` | u32 framebuffer primitives + 3x5 micro-font, xorshift RNG | — |
| `src/snake.{c,h}` | Snake 24x18, deterministic seed, score, wall/self death | ~0.9 KiB |
| `src/calc.{c,h}` | Fixed-point (1e6) expression parser + keypad UI. `+ - * / % ^ ( )`, `sqrt/abs/min/max`, `pi`, `e`. No FPU needed | ~0.1 KiB |
| `src/paint.{c,h}` | 96x64 canvas, 10-colour palette, brush radius 0-4, flood fill, eraser | 24 KiB canvas (+12 KiB BSS fill stack) |
| `src/synth.{c,h}` | 16-step sequencer, square/sine/triangle, integer-only PCM render, MIDI 60-84 note table, PIT divisor for PC speaker, WAV header builder | ~0.1 KiB |
| `src/qpu20.{c,h}` | Statevector simulator to 20 qubits (1,048,576 amplitudes), H/X gates, Grover oracle+diffusion, measurement sampling | caller buffer: 12q=64 KiB, 16q=1 MiB, 20q=16 MiB |

Host side: `host/harness.c` (screenshots + WAV), `host/qpu_bench.c`,
`host/ppm2png.py` (stdlib PPM->PNG), `tests/test_all.c` (55 checks).

## Run (host)

```sh
make all      # build + freestanding check (no libc symbols in src/)
make test     # 55 assertions, exit code
make shots    # screenshots/*.ppm+png, audio/synth-demo.wav
make bench    # QPU 12/16/20q Grover timing + memory
```

## QPU-20 honest comparison

Classical simulation only — no quantum hardware, no mining advantage.
Each added qubit doubles memory and roughly doubles per-iteration
cost; Grover iteration count also grows as sqrt(N), so a full run
costs ~2.83x per added qubit. Measured on this VM (see RESULTS.md):
12q full Grover ~0.13 ms, 16q ~15 ms, 20q ~1.1 s at 16 MiB.
Versus the old QPU-12 window (hardcoded N=16 integer demo in
`kernel.c:prog_qpu12`), this is a real statevector: arbitrary marked
state, H/X gates, measurement sampling, norm preserved. In-OS, 20q
needs a dedicated 16 MiB static region — the kernel heap
(`HEAP_SIZE 0x1000000`) is exactly 16 MiB total, so do **not**
kmalloc the 20q buffer; reserve e.g. `static qpu_amp qpu_buf[1<<20]`
in BSS or cap in-OS at 16q (1 MiB) and keep 20q host-side. Doubles
are fine in-kernel: SSE is enabled in `src/entry.S`.

## Integration into v2 ISO (not done here — src/ untouched)

1. Copy `src/*.c src/*.h` into `~/workspace/ai-os/src/` (rename
   `fb.*` -> `gpfb.*` if it collides), add `fb snake calc paint
   synth qpu20` to the compile list in `build-v2.sh`.
2. Window slots: `k.h` `#define NWIN 11` -> `15`. New windows:
   11 Snake, 12 Calculator, 13 Paint, 14 Synth. Window 4 retitled
   "QPU-20". Extend `wins[]`, `icons[]`, `zorder[]` in `gui.c`
   (same stage geometry), palette entries, and the dock.
3. Drawing: in `gui.c:draw_window`, add branches that wrap the
   backbuffer and call the module draw fn, e.g.
   ```c
   else if(i==11){ gp_fb f={BB,FBW,FBH,FBW};
     snake_draw(&f,bx,by,cw,body_bottom-by,&snake_state); }
   ```
   Same pattern: `calc_draw`, `paint_draw`, `synth_draw`,
   and replace the hardcoded QPU-12 chart with
   `qpu_draw(&f,..., &qpu_state, marked, "GROVER")`.
4. Shell (`kernel.c`): add to `progs[]` and `run_prog`:
   `snake`, `calc`, `paint`, `synth` (open window), plus
   `qpu20 [qubits] [marked-hex]` running real Grover + ledger entry,
   and `calc <expr>` evaluating inline. Update `help`/`progs` text.
5. Input routing:
   - Snake: in the key handler, when focus==11, arrows/WASD ->
     `snake_set_dir`; step from the tick loop every ~12 ticks
     (100 Hz tick) while window open; `R` re-inits with new seed.
   - Calc: focus==12, printable keys + Enter(`=`) + Backspace(8)
     -> `calc_ui_key`; mouse clicks on keypad cells likewise.
   - Paint: focus==13, mouse down/drag inside canvas ->
     map `(mouse_x-cx)/scale` -> `paint_stroke(prev,cur)`;
     palette row click sets `p.color`; keys B/F/E tool, `[`/`]` brush.
   - Synth: focus==14, click step grid toggles/edits notes;
     Play walks steps on tick timer and drives the PC speaker:
     PIT channel 2 divisor = `synth_pit_divisor(midi)`, ports
     0x43=0xB6, 0x42=lo, 0x42=hi, gate via port 0x61 bits 0-1.
     AC97 later: DMA the `synth_render` PCM buffer instead.
6. Static state in kernel.c/gui.c: `static snake`, `static calc_ui`,
   `static paint` (24 KiB), `static synth`, QPU buffer per note above.

## Labels

- PROVEN (host): all logic, rendering, WAV, Grover probabilities and
  timings — receipts in RESULTS.md.
- UNVERIFIED: in-OS behaviour (window wiring, keyboard/mouse routing,
  PC-speaker output, 20q BSS placement in the ISO) — not integrated,
  `src/` was read-only for this sprint.
