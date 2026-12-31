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
   Do not enable int8 fallback by default or pass secrets.
   To enable automatic private checkpoint and candidate saving in this supervised
   session, set os.environ['AIOS_SAVE_DRIVE']='1'. Leave off for session-local
   work. The notebook requests ordinary Colab Drive mount consent only after
   the reviewed model and dataset context is validated. Approve that prompt
   yourself. Do not mount if you are running unreviewed code or dependencies.
   Nothing is uploaded to public folders or GitHub from the notebook.
4. Run preflight, inspect GPU/runtimes and confirm limits before running cell 2.
   Existing cell 2 explicitly pip-installs dependencies, cell 4 downloads the
   chosen Hugging Face model weights, and optional cell 10 clones llama.cpp
   and installs converter packages. These are online operations, not tests.
   Dependency/model availability and GPU/VRAM behavior have not been verified.
   After the stages and opt-in are verified, run the canonical notebook in order once under supervision. Stop on any error. GGUF export is optional and requires AIOS_EXPORT_GGUF=1; no GitHub dispatch is performed from the notebook.
5. Cells 7 and 9 never execute candidate code and hold parent. No evaluation,
   promotion, dispatch, or release is authorized. The notebook ledger remains
   session-local and is not the GitHub ledger. Independent evaluation in an
   isolated environment remains mandatory.

## Optional private checkpoint/resume
Only verified fleet-dataset runs may use this mode. Checkpoints are written
locally by Trainer and copied after a successful intermediate save into
MyDrive/AIOS-private-training/generation-<generation>/<training_run_id>/.
The model/cache is not saved to Drive. No shared-folder settings are changed.
The folder is a new app-private path in the user's own Drive; do not select a
shared folder or share this folder. Colab mount gives the runtime access to
Drive, so use only the reviewed notebook and pinned dependencies.

The completed checkpoint manifest contains exact receipt context, the loaded
Hugging Face model revision, canonical training-configuration/package-version
digest, step and the hash/length of every required Trainer file. A partial
copy is quarantined; previous checkpoints are kept. At most four completed
intermediate checkpoints and a 4 GiB per-run persistence cap are enforced;
disk/quota errors halt rather than silently losing durability. A final
verified training receipt and both PEFT adapter files are saved automatically
to the run's training-return folder. No paid upgrade or promotion occurs.

Record EXPECTED CHECKPOINT CONTEXT and RETAIN CHECKPOINT DIGEST INDEPENDENTLY
outside the mounted Drive (for example, the owner-retained engineering ledger).
The checksum displayed by a file read from Drive is not itself trusted.
Trainer optimizer/scheduler/RNG files may use pickle; never restore from a
self-reported checksum or a manifest found on Drive alone.

After interruption, restart only in an authorized supervised Colab session:
1. Stage the identical reviewed source commit and exact verified dataset
   handoff; keep the same Action-generated training correlation ID.
2. Set AIOS_SUPERVISED_RUN=1 and AIOS_SAVE_DRIVE=1.
3. Set AIOS_MODEL_REVISION to the previously retained 40-character Hugging
   Face revision and AIOS_RESUME_MANIFEST_SHA256 to the independently
   retained digest of the latest completed checkpoint. These are nonsecret
   integrity identifiers, not login credentials.
4. Run all cells again. The notebook loads the exact model revision, checks
   source/model/rung/dataset/training configuration and the latest complete
   checkpoint identity, and verifies a fresh local copy before passing it to
   Trainer. It refuses missing/stale/wrong anchors, changed files, ambiguous
   steps, already-completed returns, and unsafe folder entries.
5. If a checkpoint was partially saved, do not edit its metadata or trust it
   by recomputing hashes. Preserve the earlier verified snapshot; obtain a
   new trusted digest through the supervised engineering record. Durability
   is bounded, not a claim of unattended managed Colab recovery.

A legitimate new session with no completed checkpoint starts fresh only when
no prior verified candidate exists. There is no blind unattended restart.
Existing completed training-return folders are never overwritten; verify
those results independently rather than repeating the same generation.


Local validation (no model/compute/credentials):
AIOS_TEST_CHECKOUT=/path/to/clean-pinned-checkout python notebook/test_colab_preflight.py
python tools/test_training_checkpoint.py
python notebook/test_notebook_drive.py
The full-cell fixtures mock GPU availability and /content mapping, and
use a synthetic hash-chained receipt parsed by the real ledger loader.
