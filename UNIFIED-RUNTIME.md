# Unified AIOS runtime candidate

Base: Lukesworld/aios commit 624d2e5361d444ddf300e2fb779fe492303171ff.
Status: local candidate only. Not published, dispatched or promoted. The separate
CI workflow remains independent. It now exercises the unified recovery tests.

This replaces runtime workflows continuous.yml, evolve.yml and recover-evolve.yml
with one definition, .github/workflows/evolve.yml. A single scheduled/manual
generation run reserves, fans out to 16 fleet jobs, runs four curators, assembles
and publishes the exact hash-bound dataset. An hourly recovery-only schedule,
in the same workflow definition, inspects the exact current pending reservation,
identifies the unique failed source run, requires the original verifiable
transient markers and successful artifacts and requests one failed-job rerun on
the original GitHub run ID. Successful shards retain their artifacts.
The normal and recovery controllers are gated into different concurrency groups,
no self-trigger recursion, no PAT, no automatic next-generation dispatch.

Recovery admits only attempt 1, exact workflow path, main, a supported source
event, completed original jobs and skipped recovery role. A private local marker
and an immutable GitHub artifact named recovery-claim-<source run ID> are created
before the sole POST and revalidated. Existing claims (including uncertain
outcomes) HOLD rather than retry. Claim retention exceeds GitHub's rerun window.
An operator must not delete or overwrite claim artifacts. If the controller dies
after uploading a claim but before posting, a human must reconcile; this is an
intentional availability tradeoff. External branch protection must specifically
forbid force pushes/deletion. The API protected flag alone cannot prove rules
cannot be bypassed. Account/branch policy, provider visibility delays and
server-side rerun semantics still require a bounded live canary.

No paid compute is selected, no external credentials added, and repository
variables are not changed. Standard public-hosted runners only. The existing
CONTINUOUS and AIOS_SELF_RECOVERY switches must remain off unless explicitly
authorized. The existing training_pending/HOLD_PARENT gate blocks next
generation until independent review of an actual supervised training return.
No model promotion, no training launch, no repository mutation was performed.

Migration: preserve current main and all receipts; confirm no in-flight generation
or pending reservation before cutover. Apply this reviewed diff atomically on a
candidate branch, run independent CI, test hosted schedule/dispatch, skipped
matrix topology, job outputs on a true failed-job rerun, durable artifact claim,
and protected forward-only publication before enabling auto-recovery. Do not
blindly merge/enable in a live workload. The draft retains existing normal
generation/curation/assembly/publish job bodies; only admission, generation output,
recovery gating and tests change.

## Latest review updates
- Model SHA-256 remains top-level with the previously verified pinned default.
- The quantize shard must have the pinned parent GGUF and verify its full split
  round-trip digest. A configured adapter must exist and match its SHA.
- The orchestrate shard runs an explicit bounded plan parser self-test, in
  addition to its model proposal, which is independently validated.
- Every fleet/curator output and each evaluation candidate set receives an
  output scan before upload. Assembly separately verifies task IDs, exact
  hash-bound provenance, model rung and adapter identity for parent, child
  shard 15 and child shard 16. Their identical held-out task IDs must never
  be concatenated as a single score input; no candidate is executed in assembly.
- The previous magic telemetry denominator is absent from this revision;
  tools/metrics.py uses actual runner hours. No PAT or Codespace was added.

## Independent terminal review revision (local only)
This revision extends candidate commit 227f5778bd666b4af2dbf34c04f345b8ddd06246;
it has not been pushed or dispatched. Three material defects from independent
review are corrected: the legacy resume_guard retry CLI is removed; dynamic
cycle planning retains variable duration/rows but validates the exact fixed
10/4/3/1/1/1 shard topology in Python and Go; and each held-out candidate batch
and its provenance now bind shard, original run, producing attempt, held-out
SHA, combo and adapter. Downloaded artifact folders remain isolated, and
assembly and publication verify those identities independently. Successful
attempt-one batches are accepted during a legitimate attempt-two continuation;
a copied batch or sidecar from a different shard is refused.

Origin fields are producer-reported evidence, not signature attestation against
a compromised producer. A future hosted check must verify artifact provenance
and actual rerun semantics. The Go compiler is unavailable locally, so the Go
validation edits have not been compiled in this environment. No new Actions
run was authorized. Local checks, including actual producer-to-consumer
contract with mocked model response, do not prove GPU training or live inference.
