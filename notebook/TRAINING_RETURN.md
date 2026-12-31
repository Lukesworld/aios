# Training return receipt (candidate only)
Apply the exact notebook replacement and new tools/training_receipt.py from
this directory to the reviewed repair branch; regenerate handoff against
the resulting reviewed commit (the checkout pin in the template continues
to be replaced by make_colab_handoff.py). No live GPU use was performed.

For an Action-generated handoff, the Action sets the unique 32-character correlation ID based on the run, source commit, generation and dataset. Retain handoff.json independently. For a separately supervised seed-only pilot, create an explicit fresh AIOS_TRAINING_RUN_ID. This ID is not a credential. Verify and retain the EXPECTED TRAINING CONTEXT from
cell 8 BEFORE training: match source_commit, generation, and
source_dataset_sha256 to the trusted earlier fleet handoff; dataset_sha256
is the canonical JSON of selected prompt/completion rows (same recipe as
cell 6); ensure model/rung and session ID match the intended supervised run.
Do not blindly accept expected context from a returned manifest itself.

Only trainer.train(), measured global-step agreement and loss validation,
then save_model()/tokenizer save, adapter presence and hash verification
lead to training-return.json. The manifest includes only bounded local
telemetry and the two PEFT adapter files, not tokens, prompts or secrets.
Session-local mode keeps the manifest and adapter files local. With the
explicit supervised AIOS_SAVE_DRIVE=1 opt-in, the verified receipt and two
PEFT adapter files are automatically copied into the exact private
generation/correlation folder documented in SUPERVISED.md. The private
return manifest binds those bytes to the expected model revision, training
configuration and package versions, but is still not training attestation.
No sharing, GitHub publication or promotion is performed.

Offline verification:
  from tools.training_receipt import verify_receipt
  verify_receipt("training-return.json", "adapter", expected_context)
This verifies exact context, steps/loss shape, and hashes against local
bytes and HOLD_PARENT. It is not cryptographic attestation of training;
independent review, evidence from actual supervised session, and separate
isolated evaluation remain mandatory. Seed-only output cannot pass a
fleet expected context.

The Action records a dataset-ready CYCLE with training_pending=true and
exports status.json. The controller waits rather than scheduling another
generation. Use tools/handoff_state.py against the trusted ledger and the
Action-produced handoff, returning the candidate receipt and two adapter
files with the independently retained expected context. A valid receipt yields
TRAINING_RETURNED_HOLD_PARENT, not a completed evaluation. An owner-authorized
independent execution evaluation and a trusted ledger review are still
required to release the next generation. Never write TRAINING_REVIEWED based
solely on this manifest or on any fixture output.

Tests:
  python test_training_receipt.py
  python test_notebook_receipt.py
  python tools/test_training_checkpoint.py
  python notebook/test_notebook_drive.py
12 pure-CPU tests cover positive, missing, stale, modified/linked files,
invalid telemetry, duplicate keys, non-overwrite, and seed/fleet
separation. Complete actual notebook cell8 exercised with mocked trainer,
tokenizer and paths for successful fixture, trainer failure, and missing
weights. Fixtures are synthetic, not training evidence.

The supervised recovery tests use synthetic files and mocked Trainer/Drive
calls. The complete cell 8 interruption fixture saves a checkpoint, refuses
missing/wrong independently retained anchors, restores verified local state,
saves a final candidate and refuses replay. It does not deserialize real
optimizer pickle data or prove a live Drive mount/GPU run.
