# Supervised Colab pilot — not a release
Reviewed source: Lukesworld/aios, commit 870f3cd38391d0aa8c8bf010f21c27cba01aeda2.
Patch target: notebook/colab-complete.ipynb. Use the separate generated notebook
in a new manually supervised session; do not change the clean pinned checkout.

Before running any cells:
1. Stage a clean owner-authorized checkout of the exact commit (including .git)
   in /content/aios via an authorized transfer; no credentials in the notebook.
   The staging directory is separate from the edited notebook. Verify with
   git -C /content/aios rev-parse HEAD and git -C /content/aios status --porcelain.
2. Upload the matching dataset.jsonl and dataset.sha256 to /content. The exact
   SHA-256 must have a CYCLE receipt in the pinned checkout's verified ledger.
   If that checkout lacks the applicable receipt, do not disable verification:
   stage a newer independently reviewed/pinned revision instead.
   Alternatively, only for a seed-only demonstration, leave both artifacts absent
   and explicitly opt in to the 20 fixed arithmetic seed rows.
3. In a manually run setup cell set os.environ['AIOS_SUPERVISED_RUN']='1';
   seed-only pilot additionally sets os.environ['AIOS_ALLOW_SEED']='1'.
   Do not enable int8 fallback by default. Do not mount Drive or pass secrets.
4. Run preflight, inspect GPU/runtimes and confirm limits before running cell 2.
   Existing cell 2 explicitly pip-installs dependencies, cell 4 downloads the
   chosen Hugging Face model weights, and optional cell 10 clones llama.cpp
   and installs converter packages. These are online operations, not tests.
   Dependency/model availability and GPU/VRAM behavior have not been verified.
   After the stages and opt-in are verified, run the canonical notebook in order once under supervision. Stop on any error. GGUF export is optional and requires AIOS_EXPORT_GGUF=1; no GitHub dispatch is performed from the notebook.
5. Cells 7 and 9 never execute candidate code and hold parent. No evaluation,
   promotion, dispatch, or release is authorized. Keep the candidate and
   ledger in session-local storage; exports need a separate explicit action
   and independent evaluation in an isolated environment.

Local validation (no model/compute/credentials):
AIOS_TEST_CHECKOUT=/path/to/clean-pinned-checkout python notebook/test_colab_preflight.py
The full-cell fixtures mock GPU availability and /content mapping, and
use a synthetic hash-chained receipt parsed by the real ledger loader.
