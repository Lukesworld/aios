> For the later one-workflow local candidate, see UNIFIED-RUNTIME.md. The old separate recovery controller and direct retry CLI are superseded by the unified claim-based recovery mode.

# Bounded normal-generation recovery candidate

This is a replacement candidate for the normal default-branch evolve workflow,
not the separately staged generation-zero recovery-only branch. Deploy these
files together with the independently reviewed strict model capture/curation
implementation and its tests. Do not merge the one-off recovery workflow into
main.

Before enabling, require the exact new CI success, confirm public standard
runner/no paid usage and ordinary main branch forward-only protection. Set
repository variable AIOS_SELF_RECOVERY to on (off by omission) and leave
CONTINUOUS on only when the owner intends automated compute. Recovery cannot
dispatch a new generation. It only requests one GitHub rerun of failed jobs in
an existing ordinary evolve run, once per source run (attempt 2 maximum).

Normal reserve produces an immutable reservation receipt containing exact run,
source commit, ledger commit, generation, seed, selected rows and model/adapter
hashes. The reserved ledger head and unchanged trusted source are independently
checked before each job and publication. Parent weights are pinned to the
recorded real GGUF digest unless an owner sets another explicit hash; configured
adapters require an exact SHA. Both actual curl attempts must encounter an
allowed transient transport/HTTP 5xx failure before a shard emits a retry
marker. Authentication, 4xx including 429, integrity/format, model inference
timeouts, policy/billing, stale head, ambiguous artifacts and manual
cancellation fail closed. No broad retry of model failures. Existing local
model inference retries are bounded; a failed malformed/invalid verdict cannot
acquire a recovery marker.

The separate controller uses only standard ubuntu runners and
contents:read/actions:write. It checks the official first-attempt job list,
successful shard metadata, exact reservation ZIP and per-failed-job marker ZIP
digests, exact CI for source code (ledger-only ancestor traversal if CI was
suppressed by a GITHUB_TOKEN ledger push), live main head and exact reservation
bytes. A failed job must not already possess a successful shard artifact.
GitHub's rerun-failed-jobs endpoint re-runs only failed jobs and their dependent
jobs; successful artifacts remain immutable. The controller never retries the
POST or uses a PAT. A 403 or uncertain result is a HOLD; it does not bypass
repository policy. An exhausted second attempt requires review. An active
one-off recovery run has a different name/ref and is out of scope.

Assembly performs deterministic strict model/curator validation and runs with
contents:read. Previously generated candidate code is not executed even in the
publisher. The exact source IDs/hashes, complete partitions, real-model
verdict origin, pinned combo identity, no duplicate IDs, and deterministic
deduplicated approved subset are independently re-derived. The isolated
publisher uses contents:write only for one trusted ledger-only non-force
commit. It validates official assembly ZIP digest/all member bytes, exact
reservation and trusted source CI, checks exact parent before push and
reconciles official state afterwards. An already-performed exact CYCLE can be
reconciled, not appended again, and existing release artifacts are reused only
after their exact byte equality is verified. It never publishes/promotes a
model, runs generated candidate code, launches training, or dispatches the next
generation. HOLD_PARENT and training_pending remain until the independently
verified supervised training review, using the existing brake.

Limitation: non-force pushes reject competing forward updates; a malicious
or authorized concurrent force rewind on an unprotected main cannot be made
atomic by pre-/postchecks. The supported operation requires external
forward-only protection; there is no force/lease flag or bypass. This
candidate does not modify repository rules. A failed publication after an
uncertain push is reconciled, and a manual second attempt may recover a
missing release artifact; automatic shard recovery does not retry an
unclassified publisher/assembly failure.

Verification: local tests exercise synthetic transport/job/API responses and
real deterministic assembly/ledger code using clearly marked fixture rows,
and a disposable local bare Git competitor rejects stale non-force push.
No network model inference or remote mutation is made by tests. GitHub
documents same-ref reruns and Actions:write support for installation tokens;
GITHUB_TOKEN is such a scoped token.
- https://docs.github.com/en/rest/actions/workflow-runs#re-run-failed-jobs-from-a-workflow-run
- https://docs.github.com/en/actions/concepts/security/github_token
- https://docs.github.com/en/actions/how-tos/manage-workflow-runs/re-run-workflows-and-jobs

Hosted rerun permission, dependent-job resume/output-retention semantics,
artifact reuse, actual protected publication and live supervised training
remain unverified until a bounded real run demonstrates them. Do not claim
self-healing activation merely from CI success.
