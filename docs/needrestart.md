# Host restart advice on native-systemd OpenWrt

Select `openwrt-needrestart` under Utilities and optionally
`luci-app-needrestart` under LuCI applications. After an APK transaction,
the scanner answers two questions.

- Which host processes still run replaced or removed executables or libraries,
  and which service or user owns them?
- Does the configured boot target require a reboot to run the selected kernel?

```sh
sudo needrestart
sudo needrestart --json
sudo needrestart --cached --json
```

LuCI **Status → Restart Needed** shows the latest result and queues a fresh
check with **Scan now**. The overview links to this page. The scanner only
reports evidence and advice. It never restarts workloads, pulls images,
installs packages or changes boot selection.

## Scope and evidence

The design follows Debian's
[needrestart 3.11 process scan](https://sources.debian.org/src/needrestart/3.11-1.1~deb13u2/needrestart/)
and the [PID namespace fallback](https://github.com/liske/needrestart/blob/v3.11/perl/lib/NeedRestart/CONT/other.pm).
The comparison baseline is PID 1. The OpenWrt service adapters also account
for host services that use PID isolation, including procd jails. The scanner
has no runtime inventory, application allowlist, rule files or plugin loader.

1. Compare the device and inode of `/proc/PID/ns/pid` with PID 1. Exclude a
   different PID namespace unless procd owns the process or libsystemd
   identifies the service that directly owns its cgroup. A delegated child
   cgroup alone cannot claim its parent service.
2. Check the root and mount namespace. A host service can have a private mount
   or user namespace. A host chroot can retain code loaded before it changed
   root. A separate root in a separate mount namespace needs evidence of a
   host executable. The installed and loaded executable must refer to the same
   object, or a deleted executable must correspond to an installed APK path on
   the same device. Never enter a target namespace or inspect the contents of
   an independent filesystem.
   If the PID namespace is shared and the root cannot be inspected, require
   a different mount namespace and a unique root device absent from PID 1's
   mount table. The executable must appear in the mappings and every file-backed
   code mapping must use that device. Directly managed services and verified
   host executables stay in scope. Ambiguous evidence retains partial coverage.
3. For included processes, inspect `/proc/PID/exe` and file-backed executable
   mappings from `maps`. Use `map_files` when content comparison is needed.
   Resolve paths with `openat2` and `RESOLVE_IN_ROOT | RESOLVE_NO_MAGICLINKS`.
   A private bind mount can retain an old package inode, so compare deleted APK
   paths against the host installation. Recheck PID start time before attributing
   evidence. Unknown owners stay visible.
4. Record removed native code and changed executables or libraries. Equal
   readable replacements are suppressed. A device/inode mismatch alone is
   inconclusive. ELF comparisons stream through fixed buffers and reuse results
   during the scan only while identity, size, mtime and ctime remain unchanged.
   A deleted executable with an ELF replacement can still be reported if the
   old bytes are inaccessible.

The APK database annotates evidence with the current package and installed
version. An unowned, removed or locally installed host binary can still be
reported. The in-memory version is never inferred. Independent containers,
application sandboxes and their deployments are outside the host check.
Excluded processes increment `processes_excluded` without making the report
partial. Missing host identity, unreadable live mappings or exceeded limits
are reported separately. Ordinary process exits do not count as failures.

This is a point-in-time check. It cannot establish the state of interpreted
source, in-place overwrites without a retained old object, anonymous or JIT
code, remote updates, microcode or service health. A complete result only
describes the assessed scope.

## Ownership and advice

- The OpenWrt service slice and running ubus instances identify the original
  procd service, including legacy descendants. Advice points to its init
  script. Transient instance units belong to procd.
- libsystemd identifies system and user services. After collecting evidence,
  the scanner asks the correct manager about manual starts and stops,
  dependencies, delegation, persistent oneshot state and stop behavior.
  A direct restart recommendation requires an active unit with a main PID.
  For `KillMode=process` or `mixed`, only recommend it when the sole affected
  process is the main PID. Residual processes in stopped units remain visible
  for maintenance review. The scanner uses fixed
  `systemctl show` arguments and a clean environment. User-manager queries
  run with the owning account's credentials. A refusal or inconclusive reply
  leaves the finding visible and calls for maintenance review.
- PID 1 requires maintenance review. Treat system and procd service restarts
  as potentially disruptive, even if the manager permits a restart. Review
  connectivity and dependencies before acting. Session and unassigned
  processes receive application or owner guidance.

Kernel advice reads `/etc/openwrt-kernel/state.json`. For kernel packages
(schema 2), compare the configured default with the running release and
account for a counted boot. A different default can also be a rollback.
For generation-based installations (schema 1), verify the GRUB one-shot
selection and exact ABI. A same-ABI trial is optional. An unarmed or rejected
selection is incomplete. Use `kernelctl status` and `kernelctl check` to
investigate. The scanner never arms, confirms or removes a kernel.

## Report and compatibility

The atomic root-only cache is `/run/openwrt-needrestart/report.json`.
The CLI returns 0 for a complete check, 2 for partial or stale coverage and
1 for a failed request. Findings alone do not change the exit status.
The worker accepts a valid partial report as a completed job.

The host report keeps the version 1 envelope, boot ID, timestamp, aggregate
`complete`, `scan_status`, warnings, process counts, `services` and `kernel`.
Version 1.1 adds `scope: "host"` and `checks.host.status` and
`checks.kernel.status` (each `complete` or `partial`). Additional true flags
inside a check identify specific gaps, such as `inaccessible` or `abi`.
No container or application inventories are emitted. Consumers of earlier
reports must stop using those arrays. Upgrade the scanner and LuCI together
and run a fresh scan. CLI and RPC ignore pre-migration caches. A boot ID
mismatch marks the report stale and hides obsolete actions in text and LuCI.

The read ACL exposes only `luci.needrestart.status` and `luci.needrestart.scan`.
The latter queues a fixed request with no caller-supplied executable or
arguments. Evidence is rendered as text.

## Transaction consistency

The live APK post-commit hook queues a request. A systemd path unit activates
a oneshot worker. Offline image assembly does not queue work. There is no
timer or resident scanner. The worker waits up to 60 seconds for the shared
APK lock, since kernel activation can finish after the ordinary commit hooks.
A manual scan waits up to 2 seconds. The scan has a 20-second deadline.
The normal input and report size limit is 4 MiB. Kernel state has a separate
16 MiB limit for retained-generation metadata.

A separate request lock and inode check protect newer requests. Changes to
package, kernel or queue inputs mark the result partial and retain a pending
request for another scan. Errors appear in the journal and RPC status.
Fresh and cached CLI queries require root and a native-systemd boot.

## Source and validation

`src/needrestart.c` handles the CLI, locks and atomic cache. `scan.c` owns
process scope, deadlines and consistency. `files.c` compares code,
`services.c` resolves ownership and advice, `kernel.c` reads boot state,
`report.c` produces JSON and text, and `util.c` contains bounded I/O helpers.

```sh
python3 scripts/tests/test-needrestart.py
python3 scripts/tests/test-luci-needrestart.py
node scripts/tests/test-luci-needrestart.js
make -j4 V=s package/custom/openwrt-needrestart/compile \
  package/custom/luci-app-needrestart/compile
```

The scanner tests compile both the production and fixture variants in the
[native sandbox](../scripts/tests/README.md#native-fixtures). Production
builds have no test root or fixture input interface.

For an authorized disposable guest, build ELF fixtures with
`python3 scripts/tests/build-needrestart-fixtures.py DIRECTORY`. In the guest,
run `scripts/tests/needrestart-guest.py --disposable-vm --fixtures DIRECTORY`.
It changes dedicated test services and temporarily changes kernel state.
See the [validation record](needrestart-validation.md) for the checks actually run.
