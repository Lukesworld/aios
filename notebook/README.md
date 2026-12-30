# Canonical notebook
Run colab-complete.ipynb in a supervised session. No keepalive or unattended boot.
Load order: 14B NF4 first, 7B coder NF4, int8 CPU-offload opt-in only (AIOS_ALLOW_INT8=1; live kernel-death receipt 30 Dec).
Drive: one silent mount attempt, pre-mounted preferred; failure degrades to /content. Seed dataset fallback if fleet dataset absent (provenance-labelled, eval gate still protects promotion). Tok/s receipt printed outside retry.
Session-local storage is ephemeral. No PAT is requested. Dispatch stays
in Actions. A missing model or incomplete evaluation holds the parent.
Retired colab-14b notebook archived outside pack (gen0-archive-2026-12-30).
