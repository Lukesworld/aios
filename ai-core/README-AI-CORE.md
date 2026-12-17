# AI core — our own tiny AI for the OS

Ben directive 17 Dec 2026: include AI in the new OS, build our OWN AI.
This is it: a byte-level transformer written and trained from scratch.
No downloaded weights, no pretrained base, no external corpus.

## Honest capability label
Tiny model (87,680 parameters, 64-byte context). Trained 3,200 steps in
3 phases, loss 4.85 -> 0.17 (training_summary.json). Weights: float32
350,752 B SHA256 f98412a9...119b4, int8 87,832 B SHA256 8595dd8f...28cc0.
Measured host inference ~244 bytes/sec on the capped VM (bench receipt
in tests/transcript.log); bare-metal speed UNVERIFIED. It knows this OS: shell
commands, ledger format, GUI, QPU-12 concepts, handoff protocol. It is
NOT Claude/Gemini-class, cannot reason generally, and will garble text
outside its training domain. A deterministic rule layer in the REPL
handles /explain, /cmd and /ledger exactly; free-text answers come from
the model and should be verified against `help`.

## Layout
- `corpus/make_corpus.py` — generates `corpus/corpus.txt` (all text written
  for this project; deterministic).
- `train.py` — numpy-only training, manual backprop, Adam, seed 42.
  `python3 train.py --gradcheck` verifies gradients numerically.
- `weights.bin` — float32 weights, format AIW1. `weights_int8.bin` —
  int8-quantised, format AIQ1 (per-tensor scale). Either loads in C.
- `src/ai_core.h/.c` — inference engine. Freestanding: no malloc, no libc
  calls, own exp/tanh/sqrt. Compiles with
  `-ffreestanding -fno-pic -fno-pie -mno-red-zone -mcmodel=kernel`
  with zero undefined symbols (checked by tests/run_tests.sh).
- `src/ai_repl.c` — assistant program, serial-friendly line protocol.
- `training_summary.json` + per-phase `training_*_stdout.log` — loss curves.
- `tests/run_tests.sh` — fixed prompt/seed transcripts + bench.

## Model
vocab 128 (ASCII bytes), ctx 64, d_model 64, layers 2, heads 4, ffn 128,
pre-LN, tanh MLP, learned positions. See training_log.json for exact
parameter count, steps, final loss and file sizes.

## C API (kernel / ISO integration)
```c
#include "ai_core.h"
static ai_model model;
static float scratch[100000];            /* >= ai_scratch_floats() */
int rc = ai_init(weights_blob, weights_len, scratch,
                 sizeof scratch / sizeof(float), &model);
char out[256];
int n = ai_generate(&model, "Q: what is the ledger?\nA:", out, sizeof out,
                    180, 0.7f, 42, 1);  /* temp, seed, stop at blank line */
```
- `ai_scratch_floats(blob,len)` returns exact scratch need (params count).
- No dynamic allocation anywhere in ai_core.c; activation workspace is
  static (~64KB). Not reentrant (single static workspace) — one AI
  thread at a time, or serialise calls.
- Weights blob can live in ISO/initrd/kernel .rodata; ai_init copies and
  dequantises into scratch, so the blob itself can be discarded after.
- Prompt format the model was trained on: `Q: <question>\nA:` then it
  completes the answer. Also `user:`/`ai:` and raw doc completion.
- Deterministic: temperature 0 = greedy; fixed seed + temperature =
  reproducible sampling (xorshift32).

## Weights format
Header 32 bytes, little-endian: magic `AIW1`|`AIQ1`, u32 version=1,
u32 vocab, ctx, d, layers, heads, ffn. Then tensors in fixed order:
tok, pos, per layer [ln1w,ln1b,qkv,qkbb,proj,projb,ln2w,ln2b,mlp,mlpb,
mlp2,mlp2b], lnw, lnb, head, headb. AIW1: raw float32. AIQ1: per tensor
float32 scale then int8 data. Matrices row-major [in][out].

## REPL protocol (serial-friendly)
One request per line; every reply ends with a line containing only `OK`.
Plain text = ask the model. `/explain`, `/cmd <goal>`, `/ledger <lines>`,
`/seed <n>`, `/temp <x>`, `/quit`. Host build: `make && ./ai_repl weights.bin`
(or weights_int8.bin). `--bench` prints measured bytes/sec.

## Retrain / grow
`python3 corpus/make_corpus.py && python3 train.py --steps 900` then
fine-tune phases per training_summary.json (`--init`, `--corpus`).
Grow path: bigger corpus (real OS docs as they land), d=128/layers=4
(raise AI_MAX_* in ai_core.h), longer ctx. Each retrain must re-run
tests/run_tests.sh and update hashes in the OS ledger/handoff.

## Proof labels
- PROVEN: training loss curve, gradcheck, C inference transcripts and
  bench in tests/ output (run receipts with exit codes).
- UNVERIFIED: running inside the bare-metal OS / Linux ISO until the
  kernel/ISO builders boot it and capture serial/GUI output.
