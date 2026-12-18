# AIOS own 708.9M weights — host package
Step 700, loss 1.3958, 11,468,800 tokens (WikiText-103 byte LM).
weights_int8.bin 709,599,656B md5 2b3dc24ce50d87b4de3c64437931edd7
sha256 5afa7c9241be6ba39c6dc5fb5f7d11be57ebfaba46f0dc33b0530d6d9370ef4e
Tier: host beside 64MiB guest (676.7MiB does not fit guest/Cloudflare).
Run: python3 own_infer.py --prompt 'The capital of France is' --tokens 48
Proven generation (temp 0.8): 'tuating of hered ded antoninatiantis fod tonist '
English-like, undertrained — SmolLM2 (llm command) is the usable LLM.
