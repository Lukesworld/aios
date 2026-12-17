# AIOS ai-core — Colab training package

Yes, Colab is the right lever: free T4 GPU is roughly 50–100× this VM's CPU
for training. No login/upload done — Ben runs the notebook in his own Colab.

## Files
- `aios_train_colab.ipynb` — open in Colab, GPU runtime, run top to bottom
- `train_colab.py` — PyTorch trainer (bf16 autocast, cosine LR, grad accum,
  Drive checkpoint + `--resume`, int8 export)
- `prepare_data.py` — open corpus builder (TinyStories + WikiText-103 +
  Dolma slice, streamed; no personal data; check licences before release)
- `aic3_format.h` — int8 weights format spec for freestanding C inference

## Configs (byte-level, vocab 256, tied embeddings)
| config | params | ctx | int8 size | tokens (Chinchilla ~20/param) |
|---|---|---|---|---|
| 10m | ~11M | 512 | ~11MB | ~220M |
| 30m | ~31M | 512 | ~31MB | ~620M |
| 100m | ~92M | 1024 | ~92MB | ~1.8B |

⚠ Fit check: guest RAM is 64MiB and the site download matters. 10m int8
fits AIOS as-is; 30m needs guest RAM bump + bigger ISO/download; 100m is a
server/desktop tier, not browser-embeddable today. Recommend 10m first run,
30m second.

## Time estimates (byte tokens, bf16, realistic MFU — estimates, not measured)
| config | T4 (free) | L4 (paid) | A100 (paid) |
|---|---|---|---|
| 10m / 220M tok | ~1–2 h | ~40 min | ~25 min |
| 30m / 620M tok | ~4–7 h (2 free sessions, resume) | ~2–3 h | ~1–1.5 h |
| 100m / 1.8B tok | ~20–35 h (many sessions) | ~8–12 h | ~4–6 h |

Free Colab: T4, sessions disconnect after idle/~12h max, GPU availability
not guaranteed. Paid Colab Pro ~US$10/mo compute units buys L4/A100 access
and longer sessions — check current pricing in Colab, it changes.

## Loss targets (byte-level cross-entropy)
- v2 today: 1.36 @ 2.2M params — fragments then loops
- <1.0: coherent sentences in-domain
- 0.7–0.85: good for size, usable assistant fragments
- Byte-level loss runs higher than BPE loss; don't compare directly to Qwen.

## Proven locally (CPU smoke, torch 2.16)
- smoke config 0.8M: train 6 steps loss 5.58→5.53, checkpoint, `--resume`
  continued at step 6, int8 export 838,978B, AIC3 header verified.
- Param counts verified: 30m=31.3M, 100m=92.0M.
- UNVERIFIED: actual Colab GPU throughput/loss (needs Ben's run), C-side
  AIC3 inference (format spec written, reader not yet built in kernel).
- Fixed 17 Dec 2026 re-verify: notebook now 10m first (3,400 steps) then
  30m (10,000), separate Drive ckpt dir per config (shared dir would crash
  resume), corpus persisted on Drive (built once), save-every 250 steps,
  export-only refuses untrained weights, resume cfg-mismatch guard,
  wikitext dataset id corrected. Syntax/JSON/config-math re-verified;
  torch not installed on VM now, so CPU smoke not rerun this pass.

## Optimization pass 17 Dec 2026 (local, no login/upload/spend)
- Trainer: batch64×accum2 (same 65,536 tok/step, half the micro-batches),
  torch.compile (unwrap-safe save/export), bf16 autocast + TF32 + cudnn
  benchmark, vectorized advanced-indexing batch, non_blocking transfer,
  one GPU sync/step (was per micro-batch), decay-only-matrices AdamW fused,
  held-out val eval every 500 (val_loss/ppl) + best.pt (bf16), atomic
  checkpoint (tmp+replace, disconnect-safe), top-k generate, vectorized
  AIC3 export (tobytes; measured 11M int8 in 0.008s vs ~1.1s per-byte loop
  extrapolated) + sha256 manifest sidecar.
- Data: blake2b dedupe, per-source manifest json.
- Notebook: optimized flags in both train cells.
- Estimates unchanged until Ben's Colab run measures tok/s: 10m 1–2h,
  30m 4–7h/2 sessions free T4. Compile warmup ~1–3min included.
- UNVERIFIED: real Colab throughput/loss (Ben one Google login + run gate);
  torch not on VM, syntax/logic tests only this pass.
