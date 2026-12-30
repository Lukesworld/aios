# Advanced stack survey — adopt/reject with receipts (30 Dec 2026)

Latest known: TRL 1.20/1.21, Unsloth v0.1.943-beta, Axolotl v0.22.0,
vLLM v0.36.0, SGLang v1.0.1, llama.cpp v1.2.0 stable.

| Category | Adopted (implemented) | Rejected + mechanism/cost |
|---|---|---|
| Training | TRL 1.20 SFTTrainer + PEFT QLoRA pinned in notebook | Unsloth: beta churn, caps TRL/transformers below latest, kernel patches conflict Colab pinned stack — revisit if T4 step-time proven bottleneck. Axolotl: multi-GPU/FSDP config weight, single T4 gains nil |
| Inference | llama.cpp v1.2.0, server --parallel 4, speculative 7B draft→14B verify (`models/inference.json`, build_cmd --model-draft) | vLLM/SGLang: GPU serving, T4 SM75 + 15GB, 14B NF4 + KV + engine overhead squeezes training co-residence; runners have no GPU at all. Wrong surface both ends |
| Eval | Inspect-style Task/Solver/Scorer (`eval/harness.py`) + SWE execution scorer, tiered-v2 20/20 ref | Inspect AI dep itself: pattern adopted, dependency not needed for 20-task frozen suite |
| Agents/orchestration | Go bounded goroutine pool + deterministic allowlist validators | LangGraph: Python graph runtime duplicates Go pool, adds state/checkpoint surface. DSPy: prompt-compile pattern noted; few-shot selection belongs in curriculum once eval volume exists |
| Data | datasets 5.2 pinned, MinHash LSH near-dup (`tools/minhash.py`), bge-small local embeddings | datasketch dep: 60-line stdlib MinHash suffices. Hosted embedding APIs: Neurons/external excluded |
| Quantization | GGUF Q4_K_M + LoRA-GGUF adapter, NF4 QLoRA training | AWQ/GPTQ: GPU-kernel formats, no CPU runner inference path |
| Observability | `tools/metrics.py` cycle metrics JSON into ledger (fallback rate, accepted/runner-hour) | hosted telemetry: external dependency, ledger is the record |
| Security sandbox | V8 isolates via worker_threads caps/timeout, vm trusted-only, restricted Python evaluator | isolated-vm native dep (see delivery/ISOLATES.md); OS sandbox still open item |

All adopted pieces wired into evolve admin shard tests. Live
Actions/Colab proof UNVERIFIED until push + supervised run.
No push/deploy/spend, no Workers AI/Neurons embedded.
