Languages by layer (best implementation, not suggestion):
- Python: ML only (PyTorch/Transformers/Colab) - ecosystem is Python, unavoidable.
- Go: fleet orchestration/workers on Actions - goroutines, static binary, temp workspaces self-clean.
- C++ via llama.cpp: runner CPU inference - fastest GGUF path, prebuilt.
- TypeScript: PWA/Workers delivery layer.
- Rust: only where a hot path proves Python/Go insufficient; not default (build time, complexity).
Temporary memory: tmpfs/temp dirs for shards/weights staging, deleted each cycle; persistence only Drive + repo.
