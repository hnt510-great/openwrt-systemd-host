# Same-Version APK Rebuild Diagnosis & Release Allocation

A published native APK identity is immutable. The publisher checks candidate
bytes against release history. It may retain the existing published APK when
both signatures verify and the complete decoded ADB stream matches. Changed
contents require a new version.

## Native release allocation

Use the native coordinator for existing signed outputs. All these checks
are local to the publication host.

Start with `./scripts/publish-changed-feeds.sh --explain-publish --package netifd`.
Inspect the report, then run `./scripts/publish-changed-feeds.sh --dry-run`
to check the candidate. If a rebuild needs a new release, preview the
allocation with `./scripts/publish-changed-feeds.sh --dry-run --allocate-rebuilds`.

A conflict row records both APK digests, signature verification, the
diagnostic report digest, the decision and any required approval. When
both views contain the same conflict, the rows share one report digest
and one release allocation. For `review_before_allocate`,
review the actual changes and supply `--approval FILE` in the digest-bound
format below. A filtered explanation still includes global blockers. Do
not submit the explanation as an approval. A preview shows a reason for
each blocked item. It writes no release numbers and may finish before any
repository solver checks.

## Digest-bound approval

For a reviewed conflict, copy `name`, `report_sha256`, `old_sha256` and
`new_sha256` from the same conflict row. Use the current diagnostic policy
version and document the reason for accepting the specific change. The
[approval reader](../scripts/allocate-rebuild-releases.py) accepts one
object or an array of objects. Replace every placeholder before use.

```json
{
  "schema": 1,
  "policy_version": "phase2-evidence-v1",
  "name": "<APK name>",
  "report_sha256": "<diagnostic report digest>",
  "old_sha256": "<published signed APK digest>",
  "new_sha256": "<candidate signed APK digest>",
  "reason": "<what changed and why the reviewed APK can be released>"
}
```

Preview the approved allocation on the same inputs.

```sh
./scripts/publish-changed-feeds.sh --dry-run --allocate-rebuilds --approval /path/to/approval.json
```

Review the entire batch. A change to the report or either signed APK
requires a fresh review. The preview cannot authorize publication.

## Allocation and recovery

For authorized publication, remove `--dry-run` only after resolving every
blocker. Under the checkout and publication locks the coordinator rereads
the producer, history, recipe, approval and `configs/native-apk-releases.mk`
and reclassifies the signed files. It reserves the entire batch atomically.
M2 and Track 1 must use their own workflows. A frozen `--artifacts` bundle
cannot request allocation.

The publication lock is released before `make rebuild-targets`. The coordinator
checks the output versions, recomputes the kernel plan, refreshes the rolling
inventory and freezes again. On a full build it reassembles the media
from the new selection. Up to three rounds may be needed. The pre-bump
signed files and diagnosis records in `$NATIVE_WORK_DIR/release-allocations/`
let a retry verify an interrupted rebuild against the original evidence.
Keep this directory and the reservation until promotion. A retry can reuse
an unconsumed reservation. If another checkout has already published that
identity, the coordinator checks the new conflict and preserves the published
bytes. A further allocation needs its own matching evidence.
Only the version metadata, matching ELF inventory
version and exact pins to the allocated APK names and versions can change.
Unexpected payloads and unrelated dependency changes stop publication.
Restore the reviewed input or review the new differences before retrying.
See the [M16 tests](native-build-m16-validation.md).

See [archived per-feed diagnostics](archive/release/per-feed-rebuilds.md)
for the former ledger, staging tools and cold-rebuild experiments.
