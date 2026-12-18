# Open-weights LLM brain — attribution

Model: HuggingFaceTB/SmolLM2-135M-Instruct, 135M parameters, Apache License 2.0.
Revision pinned: 12fd25f77366fa6b3b4b768ec3050bf629380bac
Runtime: @huggingface/transformers 3.8.1 (Apache-2.0), ONNX Runtime Web (MIT).
Browser weights: onnx/model_q4f16.onnx (WebGPU) sha256 9358cd4ce037c304621f8c194a525607ae7c5ea73239fcae4c21bd02f2e34ff7;
onnx/model_quantized.onnx q8 (WASM fallback) sha256 ecc1a19eece6494e2963cf74f78ace35916e8d0b803168ddd41db00979f18e39.
Local test GGUF: backpack-run/SmolLM2-135M-Instruct-GGUF Q4_K_M (Apache-2.0 derivative),
sha256 dd18a11b8634d1684448986b8c166f75319f52082d759654aaa8fe5bd2f057e3, 105453984 bytes.
Tier: host/WASM brain beside the 64MiB guest; not inside guest, not AIOS's own ai-core.
Weights are lazy-downloaded from Hugging Face on `llm install`/`llm ask` and browser-cached;
they are not embedded in the guest image or Cloudflare KV (112-137MB exceeds one-card deploy payload).
