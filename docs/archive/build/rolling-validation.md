# Rolling build measurements and first native release

> **Archived for reference only.** Commands and paths below belong to the original environment.
> Do not run them in a current checkout or against a live destination. See [native builds](../../local-build.md) and [publication](../../lan-apk-feeds.md).

## Native verification

The first native release was frozen and verified from the signed repository.
The frozen ISO completed a fresh VM installation. The native single-package
rebuild and Make inventory were checked, and a repeated coordinated dry-run
kept the active release unchanged. Full rolling cold-build timing and actual
cross-generation upgrade still need a later candidate.
[First native release](../release/native-publications.md#native-first-release-validation)

## Historical pre-native host checks

The signed fixture suites cover missing current outputs with retained older
APKs, equal source snapshots with altered retained bytes, retained higher
versions, reuse of the same rolling graph and timestamp after allocations,
and stale media rejection before artifact capture. The existing publisher,
kernel bundle, release allocation, router preflight and scheduled-maintenance
suites exercise the shared paths.

On 2026-11-21, the real rolling retry built kernel generation 81 in 150.09s.
A subsequent full media build completed in 333.66s. The 1,561 APKs present
after the rolling build matched byte for byte after the full media build and
after the later timing runs. The ISO static checks passed, and an isolated
frozen-artifact publication dry-run passed with 1,398 expected userspace APKs.
The isolated destination had no router preflight policy.

Three subsequent rolling/full pairs took 81.39/232.70s, 182.87/224.63s,
and 182.73/223.06s respectively. These are elapsed build-only timings, not a
validated no-op comparison: the runs executed package packing and later rolling
runs also relinked the kernel. Their median times were 182.73s and 224.63s.
The cause of this incremental invalidation remains to be investigated.

The initial parallel rolling build reported a kernel package failure. A serial
kernel package rebuild and the rolling retry succeeded. A later first warm
attempt reported a parallel luci-lib-ip failure; its serial rebuild succeeded.
Neither quiet log captured the underlying error. Source-version tests report
15 recipe/ledger reservation errors in that checkout. Those runs covered host
builds and fixture publication.
Logs, timing events, checksum lists and the ISO static receipt are retained in
`/srv/openwrt-validation/rolling-build-validation-20261121/`.
