# Qwen Coder 7B pivot — 18 Dec 2026

## Model
Qwen/Qwen2.5-Coder-7B-Instruct, 7.61B, Apache-2.0, 32K native/131K YaRN.
BF16 ~15.2GB; official GGUF Q4_K_M 4,683,073,536B sha256 509287f78cb4d4cf6b3843734733b914b2c158e43e22a7f4bf5e963800894d3c; ~6GB VRAM at 8K ctx.
No dense Qwen3-Coder-7B found; Qwen3-Coder is 30B-A3B/480B MoE class — not T4 trainable. 2.5-Coder-7B is correct pick.
Lab benchmarks: HumanEval 88.4, HumanEval+ 84.1, MBPP 83.5, MBPP+ 71.7.

## T4 feasibility
Inference Q4: yes, fast. Full fine-tune: no.
QLoRA NF4 double-quant, fp16 compute (T4 no bf16), r16-32 all-linear, seq 1024-2048, micro-batch1-2 accum8-16, grad checkpoint, paged_adamw_8bit: ~10-13GB VRAM. Adapter tens-hundreds MB. Merge on CPU RAM / export GGUF Q4_K_M.
Throughput estimate UNVERIFIED: ~1 epoch 10k examples seq1024 likely 1-3h T4.

## Dataset mix v1 (licence-checked, recheck cards at download)
- Own AIOS repo/docs/workflows (Apache-2.0 own): synthetic task->patch/test/explain, secret-scrubbed, held-out eval split. Highest value.
- ise-uiuc/Magicoder-OSS-Instruct-75K MIT (note GPT-3.5 generated provenance) subset 5-10k
- m-a-p/CodeFeedback-Filtered-Instruction Apache-2.0 subset 5-10k
- bigcode/commitpackft MIT subset (C/JS/Python/TS) 3-5k
- nvidia/OpenCodeInstruct CC BY 4.0 subset, attribution
- Tool use: Salesforce/xlam-function-calling-60k CC BY 4.0 gated; argilla/apigen-function-calling CC BY 4.0 alternative
- SWE trajectories phase2: SWE-Gym/OpenHands-Sampled-Trajectories MIT, SWE-bench/SWE-smith-trajectories MIT; upstream repo licences inherit — filter permissive only.
Avoid noncommercial/sharealike/unclear, benchmark test sets in training.

## Twice smart/efficient — honest
Not 2x general intelligence from LoRA. Target measurable: workflow task pass rate, patch applies+tests pass, tool-call validity, tokens/task, latency tok/s, retries. Baseline base Q4 vs adapter on 100 held-out AIOS tasks + HumanEval subset regression. Efficiency: Q4 vs FP16 ~3.25x smaller, adapter swap, prompt/KV discipline, speculative only if draft model measured.

## Colab one-cell (bottom Gemini prompt)
Ask bottom Gemini build ONE cell that: mounts Drive, installs pinned trl/peft/bitsandbytes/accelerate/datasets, downloads model+dataset subsets, builds own-workflow JSONL from Drive upload, baseline eval, QLoRA train resume/checkpoint Drive every 250 steps local-stage, eval, merge/export GGUF Q4_K_M + adapter to Drive, prints VRAM/tok-s/loss/pass rates. Accept fixes. No server/SSH/keepalive; interactive only. Inference cell separate session: llama.cpp GGUF Q4, chat, benchmark tok/s.

## Google credits
UNVERIFIED: no gcloud/auth in VM, no connector. Known offers: $300/90d trial; historical $1000 Vertex AI Agent Builder first-time credit reported — $300+$1000=$1300, not $1600; possible other grants. Verify read-only in browser: Cloud Console Billing>Credits + Overview free-credit pane, each billing account, expiry/eligible services. Do not enable APIs/deploy/spend until Ben approves. Note trial GPU restrictions and post-16Nov2026 credit exclusions may apply depending signup date.
