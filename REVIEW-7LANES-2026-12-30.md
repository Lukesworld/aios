# Seven-lane review — gen0 encapsulated supercomputer (30 Dec 2026)

Merged verdict: **shape proven, saturation/evolution/recursion REFUTED as coded.**
20 same-model runners fan out in one wave, but work quantum, pipeline wiring,
persistence and promotion do not yet make it a self-evolving supercomputer.
Safe today largely by inertness (kill-switch off, dead recursion, no model
executor). Live Actions/Colab behaviour UNVERIFIED throughout.

## Lane verdicts (actor + receipt)
1. Workflows saturation — REFUTED as useful saturation; 20-job matrix, 350m
   timeout, 400 rows/gen max, quantize disk peak ~18.6GB > 14GB, fallback
   build gated on 14B, ledger push `|| true`, shared-memory objects not
   persisted, assemble all-or-nothing.
2. 14B runner fit — RAM fits (~10.7–12.4/16GB), plan ~1.5 tok/s (7B ~3.0),
   57min/shard full budget; transient disk peaks ~18GB; static cache key
   prevents gen N+1 weights; batch decode (llama-server --parallel 4) is
   biggest win; private-repo 8GB tier would refute 14B.
3. Shared memory/ledger — CAS core sound single-writer, persistence REFUTED
   (objects discarded, index dangles), 20-writer chain fork PROVEN locally,
   rollback/full-rewrite undetectable unsigned, brake trusts unverified ledger.
4. Reweight/merge/quantize — documented only, NOT implemented (grep zero:
   merge_and_unload/convert/llama-quantize/gh release). Fleet re-downloads
   upstream parent forever. Cheapest closure: LoRA-GGUF adapter (~25MB) +
   parent Q4_K_M `--lora`, eval exact shipped combo.
5. Recursive safety — CONDITIONAL PASS escape / FAIL recursion: model never
   wired to executor, validators deny attacks PROVEN; brake caller passes
   current generation so self-dispatch can never fire; dispatch-input shell
   injection surface if model ever feeds inputs; PAT scope UNVERIFIED.
6. Datasets/eval collapse — HIGH risk: 10 held-out tasks ceiling-locked
   (parent 10/10 => promotion mathematically impossible), 16 distinct prompts,
   99.6% self-generated, curate never sees rows, dedupe `sort -u` no-op
   (unique ids), rung counts recorded never enforced.
7. Unused compute — width 100%, time-integrated ~2%/day at 1 cycle, ~17% at
   budget 8, autonomy 0% as coded; curate/eval parallel theatre; Releases 0%;
   rows/shard + persistent server + dependent second wave = cheapest saturation.

## Agreed fixes (priority)
P0: ungate llama build; stream quantize split; persist shared-memory objects
+ anchor index head in ledger; ledger push must succeed before dispatch;
brake caller passes NEXT + RESERVED entry; typed inputs via env; dedupe by
normalized text hash; rung/floor gate + quarantine fallback rows; LoRA-GGUF
adapter path + versioned cache key; eval set that can move (tiered, parent
60–85%) + re-eval shipped GGUF; execution-verify training rows, curate real
rows, external ground-truth mix.
P1: llama-server parallel slots; deadline-driven shard budget; seed-job for
cache; pin llama.cpp/actions/MODEL_SHA256; per-job permissions; flock/per-shard
index fragments; brake verifies chain, fail-closed; provenance stamps
(generation/weight hash/prompt hash/seed); collapse monitors ledgered.

## Proof labels
PROVEN locally: matrix/timeout/cache arithmetic, shared-memory self-test +
concurrency fork + rollback, validator attack denials, eval HOLD_PARENT,
grep absence of merge/convert code, dedupe no-op simulation.
UNVERIFIED live: runner tok/s/RAM/disk peaks, cache restore bandwidth,
Colab training/merge, orphan branch, self-dispatch, PAT scope, repo tier.
