# Results — games-qpu sprint, 17 Dec 2026 (~05:06-05:36 AWST)

## PROVEN (host receipts)

- `make all` exit 0. Freestanding check: `src/*.c` compiled
  `-ffreestanding -fno-builtin`, zero non-internal undefined symbols
  (only `gp_*` cross-module refs). Style warnings only
  (`-Wmisleading-indentation` from compact kernel-style layout).
- `build/test_all` exit 0: **55/55 passed** (`build/test-output.txt`).
  Snake init/seed-determinism/move/reverse-reject/eat+grow+score/
  food-not-on-body/wall-death/self-death; calculator 14 eval cases
  (precedence, parens, 1/3=0.333333, 2^10, sqrt, min/max/abs, pi,
  0.1+0.2=0.3) + div0/syntax/domain errors + UI keys; paint pixel,
  stroke, flood fill, demo >=6 colours; synth A4 sine+square measured
  439 Hz by zero crossings, WAV header/data-size, PIT divisor;
  QPU Grover p>0.90 at N=16 (0.9613), 256 (0.9862), 4096 (0.9999),
  norm=1, measurement hits 190/195/200 of 200, H-gate identity.
- Screenshots rendered 800x600 and visually inspected (all legible,
  correct content): `screenshots/{snake,calculator,paint,synth,
  qpu20}.png`. Snake demo autopilot: len 14, score 110, 171 ticks.
  Calculator shows `sqrt(144)+3*7^2 = 159`. QPU chart marked
  0x00A5A p=99.99%. Synth waveform fixed after first inspection
  (too dense) and re-inspected.
- `audio/synth-demo.wav` 320,748 B, 160,352 samples @44.1 kHz mono
  16-bit, 3.64 s demo tune.
- QPU bench (`build/bench-output.txt`, exit 0), full Grover run
  (init+optimal iters, shot = one complete run ready to measure):

  | qubits | N | iters | memory | sec/run | shots/sec | p(marked) |
  |---|---|---|---|---|---|---|
  | 12 | 4,096 | 50 | 64 KiB | 0.000131 | 7,650 | 0.999945 |
  | 16 | 65,536 | 201 | 1.0 MiB | 0.015023 | 66.6 | 0.999988 |
  | 20 | 1,048,576 | 804 | 16.0 MiB | 1.067 | 0.94 | 1.000000 |

  12->16q: 115x time; 16->20q: 71x time; memory 16x each step.
  Measurement sampling at 12q: ~170k shots/sec, 19,999/20,000 hits.
  (Two bench runs: 20q 1.24 s and 1.07 s — VM under load, ~230-410 MB
  RAM available during sprint; treat timings as ±20%.)

## UNVERIFIED

- In-OS integration: window slots 11-14, shell commands, keyboard/
  mouse routing, tick-driven snake/synth, PC-speaker output, 20q
  16 MiB buffer placement in ISO. `src/*` untouched per task;
  step-by-step wiring in README.md.
- AC97 audio path (PCM buffer + WAV header ready; no driver here).

## Artefacts (bytes, sha256 prefix)

- src/ 12 files, 31,587 B total. Key: calc.c 6,582 `7ac27959`,
  qpu20.c 4,138 `ed4b5dac`, paint.c 4,044 `4452130c`,
  synth.c 4,746 `00af806f`, snake.c 2,874 `47a963cb`, fb.c 2,592 `6bf35179`
- tests/test_all.c 6,738 `9d21af81`; host/harness.c 4,018 `a57cf85d`;
  host/qpu_bench.c 2,141 `c22112a9`; Makefile 1,311 `6d84c3b9`;
  README.md 4,768 `8ff2a2de`
- screenshots: snake.png 8,579 `93a23552`, calculator.png 9,794
  `3caaf995`, paint.png 8,144 `795de08e`, synth.png 10,147
  `91d2e40b`, qpu20.png 6,304 `c0ca4962`
- audio/synth-demo.wav 320,748 `e327f32a`
- build/test_all 43,464 `bba61921`, build/harness 39,656 `ca0f0c10`,
  build/qpu_bench 21,352 `084b2d23`
