# Rolling builds and VM artifacts

Full builds, rolling builds and retries use the [same incremental workspace](local-build.md#复用同一套构建目录).
For a package-only build, use the rolling target from the repository root.

```sh
python3 scripts/build-and-publish.py build-only --rolling -j16
```

For production on this host, use `./scripts/publish-changed-feeds.sh --explain-publish`
to inspect existing outputs. Jenkins requires a [frozen candidate with media](#vm-validation).

For a separate writable destination, preview with
`./scripts/build-and-publish.sh --rolling --dry-run -j16`. This can reserve
a kernel generation. For existing signed outputs, use
`./scripts/publish-changed-feeds.sh --dry-run` to avoid a build. Removing
`--dry-run` requests publication and requires authorization.

The rolling target builds the package dependency graph and assembles the
kernel channel from the same compiled kernel and modules as a full build.
It skips rootfs installation, firmware image creation, and the installer ISO.
The coordinated publisher generates and signs the feed indexes. Omit `--rolling` for a full build with media.

The rolling build checks the APK paths, names with ABI suffixes, effective
versions and architectures reported by Make against the unified signed
repository and its producer ledger. A missing output or conflicting producer
blocks artifact capture. Release preparation also audits retained packages. Current sources mean this checkout and its synced feeds, with the
working configuration and ledger. The build does not fetch upstream versions.

When explicitly enabled, automatic release allocation reruns the rolling
package graph after applying the ledger, so exact reverse dependencies can
be repacked. An allocation from an unsuccessful retry stays in the ledger for
inspection. Preview and allocation are separate operations.

## VM validation

The [Jenkins release job](lan-apk-feeds.md#jenkins) always includes a VM gate.
Use a new bundle path only when freezing a new candidate. For the same
candidate, reuse its verified bundle and have the local AI [select cases](vm-test-selection.md)
before submission. Account for boot and upgrade risks, including changes to
the kernel series or configuration. Keep all package, module and ABI checks.
Use the combined EFI image for relevant boot and runtime behavior and the
installer ISO for actual installation and offline component checks. For a
rolling upgrade regression, upgrade a VM from the previous release against an
isolated feed containing the candidate APKs.

```sh
python3 scripts/build-and-publish.py build-only --vm-artifacts /path/to/new/candidate -j16
```

Record the SHA-256 of `manifest.json`, the frozen
`openwrt-x86-64-generic-squashfs-combined-efi.img.gz` and, when present,
`openwrt-x86-64-generic-installer.iso` with the VM results. Submit that same
bundle and the plan for an authorized release. Jenkins runs the VM checks
and verifies the captured inventory and both signed views locally on the host.
The [M16 coordinator](lan-apk-feeds.md#native-publication) never
contacts a router. Device upgrades require independent authorization.

## Measuring the change

Settle each build path once and measure at least three warm builds with unchanged
inputs. Repeat the comparison with the same single package release change in
each paired run. Record separate wall times for the build and publisher. Record cleanup, package compilation and
packing, kernel bundle, rootfs, image, ISO and publication times. For a matched
comparison, hold the source, config, signing key, timestamp, retained directories
and initial feed state fixed.

Compare APK identities, dependency metadata and byte hashes across paths, then
check that rolling followed by a full build produces valid fresh media.
Historical full-build stage totals include kernel bundle and other shared work
and cannot be counted as rolling savings.

The original investigation recorded per-stage timings, warm-build invalidation
evidence, and profiling follow-ups. Read that historical handoff from the
repository root when investigating the remaining performance gap:

```sh
git show 687fab97f03e0bbafa3724e2563542b9b8434aef:docs/incremental-build-acceleration-plan.md
```

See the [archived rolling measurements](archive/build/rolling-validation.md)
and [pre-M16 native VM run](archive/native/native-build-incremental-20261216.md)
for historical results.
